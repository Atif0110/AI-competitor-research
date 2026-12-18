"""Bounded public search. Only provider abstracts or fetched pages become evidence."""
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from html import unescape
from itertools import zip_longest
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

import requests

from app.research.fetching import content_hash, normalize_link
from app.research.models import PageDocument, ResearchPlan
from app.research.salience import terms
from app.storage.documents import tokenize

logger = logging.getLogger(__name__)
_AGENT = "FolioResearch/1.0 (https://github.com/Atif0110/AI-competitor-research)"
_arxiv_lock = threading.Lock()
_crossref_lock = threading.Lock()
_next_arxiv = 0.


@dataclass
class Discovery:
    urls: list[str] = field(default_factory=list)
    prefetched: dict[str, PageDocument] = field(default_factory=dict)
    attempts: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


def _get(url, **params):
    response = requests.get(url, params=params, headers={"User-Agent": _AGENT},
                            timeout=(8, 10), allow_redirects=False)
    response.raise_for_status()
    return response


def _clean(text):
    return " ".join(re.sub(r"</?[a-zA-Z][^>]*>", " ", unescape(text or "")).split())


def _abstract(url, title, body, year, source):
    title, body = _clean(title), _clean(body)
    url = normalize_link(url, url)
    if not url or not title or len(body) < 100:
        return None
    date = f" · {year}" if re.fullmatch(r"\d{4}", str(year)) else ""
    return PageDocument(
        url=url, final_url=url, title=title[:195], text=body[:8000],
        markdown=f"## Abstract · {source}{date}\n\n{body[:8000]}",
        origin="abstract", scraper=source, content_hash=content_hash(body),
    )


def crossref(query, limit):
    with _crossref_lock:
        payload = _get("https://api.crossref.org/works", **{
            "query.bibliographic": query, "filter": "has-abstract:true,type:journal-article",
            "rows": limit, "select": "DOI,title,abstract,published",
        }).json()
    for item in payload["message"]["items"]:
        doi = item.get("DOI", "")
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            continue
        dates = (item.get("published") or {}).get("date-parts") or []
        year = dates[0][0] if dates and dates[0] else ""
        yield _abstract("https://doi.org/" + quote(doi, safe="/:()"),
                        (item.get("title") or [""])[0], item.get("abstract"), year, "Crossref")


def arxiv(query, limit):
    global _next_arxiv
    tokens = list(dict.fromkeys(re.findall(r"[a-zA-Z0-9]+", query)))[:6]
    if not tokens:
        return
    with _arxiv_lock:
        if time.monotonic() < _next_arxiv:
            raise RuntimeError("arXiv cooldown")
        try:
            response = _get("https://export.arxiv.org/api/query",
                            search_query=" AND ".join(f"all:{t}" for t in tokens),
                            max_results=limit)
        finally:
            _next_arxiv = time.monotonic() + 3.1
    feed = ElementTree.fromstring(response.content)
    atom = "{http://www.w3.org/2005/Atom}"
    for entry in feed.findall(atom + "entry"):
        path = urlparse(entry.findtext(atom + "id", "")).path
        if not re.fullmatch(r"/abs/[\w./-]+", path) or ".." in path:
            continue
        yield _abstract("https://arxiv.org" + path, entry.findtext(atom + "title"),
                        entry.findtext(atom + "summary"), entry.findtext(atom + "published", "")[:4], "arXiv")


def wikipedia(query, limit):
    payload = _get("https://en.wikipedia.org/w/api.php", action="query", generator="search",
                   gsrsearch=query, gsrlimit=limit, prop="extracts", exintro=1,
                   explaintext=1, exlimit=limit, format="json", formatversion=2).json()
    pages = sorted(payload.get("query", {}).get("pages", []), key=lambda p: p.get("index", 0))
    for row in pages:
        title = row["title"]
        body = " ".join(row.get("extract", "").split())[:5000]
        if len(body) < 100 or "may refer to:" in body:
            continue
        url = "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_"))
        yield PageDocument(url=url, final_url=url, title=title, text=body,
                           markdown="## Wikipedia introduction\n\n" + body, origin="encyclopedia",
                           scraper="MediaWiki", content_hash=content_hash(body))


def discover(plan: ResearchPlan, backend, scope: str, limit: int) -> Discovery:
    out = Discovery()
    if limit <= 0 or not backend.available:
        return out
    queries = list(dict.fromkeys(q.strip() for q in plan.search_queries if q.strip()))
    focus = plan.objective or plan.subject
    keywords = list(dict.fromkeys(tokenize(re.sub(r"[-.]", " ", focus))))
    compact = " ".join(t for t in keywords if t not in {
        "affect", "impact", "research", "studies", "evidence", "papers", "explain",
    })[:320] or focus[:200]

    def attempt(name, fn, *args):
        out.attempts.append(name)
        try:
            return [item for item in fn(*args) if item is not None]
        except Exception as exc:
            logger.info("Discovery unavailable: %s (%s)", name, type(exc).__name__)
            return []

    if scope == "papers":
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(attempt, name, fn, compact, min(20, limit * 2 + 4))
                    for name, fn in (("Crossref", crossref), ("arXiv", arxiv))]
            lists = [job.result() for job in jobs]
        if not lists[0] or not lists[1]:
            unavailable = "Crossref" if not lists[0] else "arXiv"
            if any(lists):
                out.notices.append(f"{unavailable} returned no usable abstracts.")
        seen = set()
        query_terms = terms(compact)
        for group in zip_longest(*lists):
            for doc in group:
                if not doc or doc.url in plan.seed_urls or doc.title.casefold() in seen:
                    continue
                hits = query_terms & terms(doc.title + " " + doc.text)
                if len(hits) < min(2, len(query_terms)):
                    continue
                seen.add(doc.title.casefold())
                out.prefetched[doc.url] = doc
                out.urls.append(doc.url)
                if len(out.urls) >= limit:
                    return out
        if not out.urls:
            out.notices.append("No matching abstracts returned. Try fewer keywords or add a direct paper URL.")
        return out

    # Interleave distinct queries, then prefer the first result from each host.
    if not plan.comparison and queries:
        # Look for counter-evidence alongside the primary question.
        queries = [queries[0], compact + " limitations independent evidence"]
    branches = (queries or [focus])[:min(limit, 5 if plan.comparison else 2)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        background = None
        if backend.name == "duckduckgo" and not plan.seed_urls and not plan.comparison:
            background = pool.submit(attempt, "Wikipedia", wikipedia, compact, min(4, limit))
        jobs = [pool.submit(attempt, backend.name, backend.search, query, min(12, limit + 2))
                for query in branches]
        batches = [[hit.url for hit in job.result()] for job in jobs]
        intros = background.result() if background else []
    hosts, later = set(), []
    for group in zip_longest(*batches):
        for url in group:
            if not url:
                continue
            url = normalize_link(url, url)
            if not url or url in plan.seed_urls or url in out.urls or url in later:
                continue
            host = urlparse(url).hostname
            (later if host in hosts else out.urls).append(url)
            hosts.add(host)
    if not out.urls and backend.name == "duckduckgo" and not plan.seed_urls:
        # Keep a blocked search endpoint from turning an academic question
        # into a report based entirely on encyclopedia introductions.
        query_words = terms(compact)
        papers = []
        if len(query_words) >= 2 and not query_words & {"pricing", "plans", "prices", "subscription"}:
            titles = set()
            for doc in attempt("Crossref", crossref, compact, min(20, limit * 3)):
                title = doc.title.casefold()
                if title in titles or len(terms(title) & query_words) < 2:
                    continue
                if len(terms(doc.text) & query_words) < max(2, (2 * len(query_words) + 2) // 3):
                    continue
                titles.add(title)
                papers.append(doc)
            papers.sort(key=lambda doc: (
                len(terms(doc.title + " " + doc.text) & query_words),
                len(terms(doc.title) & query_words),
            ), reverse=True)
        if papers:
            out.notices.append("Web search returned no links. Matched journal abstracts from Crossref instead.")
        elif intros:
            out.notices.append("Web search returned no links. Using Wikipedia for background.")
        # Keep the strongest background source, then prefer independent papers.
        choices = papers[:1] + intros[:1] + papers[1:] + intros[1:]
        for doc in choices:
            if doc.url not in out.prefetched:
                out.prefetched[doc.url] = doc
                out.urls.append(doc.url)
            if len(out.urls) == limit:
                break
        return out
    if out.urls and intros and limit >= 2 and not any(d.url in out.urls for d in intros):
        top = intros[0]
        if len(terms(compact) & terms(top.title)) >= min(2, len(terms(compact))) and terms(compact):
            out.urls.insert(1, top.url)
    for doc in intros:
        if doc.url not in out.urls and doc.url not in later:
            if out.urls:
                continue
            later.append(doc.url)
        out.prefetched[doc.url] = doc
    out.urls = (out.urls + later)[:limit]
    return out
