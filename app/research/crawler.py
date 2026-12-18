"""Deep crawler.

Breadth-first over links, but budget-aware and relevance-driven:

* the frontier is ordered by how well a URL looks for the plan (path/title
  signals, plan keywords), so the budget is spent on pages that can actually
  answer the sub-questions;
* per-host, per-depth and total page ceilings stop one site (or one run) from
  consuming the whole budget;
* external links are only followed for high-signal paths and never leave the
  approved host set unless the plan asked for it.

Every fetched page is returned as a ``PageDocument`` with evidence metadata
(hash, HTTP status, scraper, depth) attached.
"""
from __future__ import annotations

import asyncio
import heapq
import itertools
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse

from app.config import settings
from app.research.fetching import (
    Fetcher,
    FetchResult,
    content_hash,
    looks_like_document,
    normalize_link,
    parse_page,
)
from app.research.models import PageDocument, PageType, ResearchPlan
from app.research.url_discovery import discover_urls_for_host
from app.url_safety import is_public_http_url, public_fetch_guard_enabled

logger = logging.getLogger(__name__)

_HIGH_SIGNAL_SEGMENTS = {
    "pricing", "price", "plans", "plan", "products", "product", "features",
    "compare", "comparison", "vs", "alternatives", "reviews", "review",
    "customers", "stories", "case-studies", "case-study", "testimonials",
    "faq", "docs", "documentation", "guides", "blog", "news", "updates",
    "changelog", "release-notes", "about", "company", "team", "enterprise",
    "security", "integrations", "download", "specs", "specifications",
}

_LOW_SIGNAL_SEGMENTS = {
    "login", "signup", "sign-in", "sign-up", "register", "cart", "checkout",
    "account", "profile", "settings", "logout", "privacy", "terms", "legal",
    "cookie", "cookies", "press", "careers", "career", "jobs", "community",
    "events", "webinars", "podcast", "rss", "sitemap", "search", "tag", "tags",
}

_ALWAYS_SKIP_SEGMENTS = {
    "login", "signup", "sign-in", "sign-up", "register", "cart", "checkout",
    "account", "profile", "settings", "logout", "sitemap", "rss",
}

_PAGINATION_KEYS = {"page", "paged", "offset", "cursor", "after", "before", "start"}

_PLAN_STOP_WORDS = {
    "about", "across", "after", "also", "among", "and", "are", "based", "being",
    "between", "can", "does", "each", "from", "have", "how", "into", "into", "its",
    "many", "more", "most", "other", "their", "them", "there", "these", "they",
    "this", "those", "through", "under", "what", "when", "where", "which", "while",
    "with", "within", "without", "would", "your", "company", "competitor", "evidence",
    "research", "source", "sources", "page", "pages", "information", "findings",
}

_TYPE_SEGMENTS = {
    "pricing": ("pricing", "price", "plans", "plan", "billing", "subscription"),
    "product": ("product", "products", "product/", "shop", "store", "features"),
    "review": ("review", "reviews", "testimonials", "ratings", "customers"),
    "docs": ("docs", "documentation", "guide", "guides", "help", "api", "reference"),
    "company": ("about", "company", "team", "mission", "careers"),
    "comparison": ("compare", "comparison", "vs", "versus", "alternatives"),
    "listing": ("listing", "listings", "directory", "marketplace"),
    "legal": ("privacy", "terms", "legal", "compliance", "dpa"),
    "article": ("blog", "news", "post", "posts", "article"),
}


@dataclass
class CrawlBudget:
    max_pages: int = 12
    max_depth: int = 2
    max_pages_per_host: int = 8
    follow_external: bool = True
    max_external: int = 4
    concurrency: int = 3
    max_concurrency_per_host: int = 2

    @classmethod
    def from_plan(cls, plan: ResearchPlan, overrides: Optional[dict] = None) -> "CrawlBudget":
        overrides = overrides or {}
        return cls(
            max_pages=int(overrides.get("max_pages") or plan.max_pages or settings.deep_max_pages),
            max_depth=int(overrides.get("max_depth") if overrides.get("max_depth") is not None else plan.max_depth),
            max_pages_per_host=int(settings.deep_max_pages_per_host),
            follow_external=bool(overrides.get("follow_external", True)),
            max_external=int(overrides.get("max_external", 4)),
            concurrency=max(1, min(8, int(settings.deep_concurrency))),
            max_concurrency_per_host=max(1, min(8, int(settings.deep_max_concurrency_per_host))),
        )


@dataclass
class CrawlOutcome:
    pages: List[PageDocument] = field(default_factory=list)
    frontier_seen: int = 0
    external_used: int = 0
    budget_exhausted: bool = False
    errors: List[str] = field(default_factory=list)
    pages_selected: int = 0
    pages_in_flight: int = 0
    max_in_flight: int = 0
    max_depth_reached: int = 0
    fetch_duration_s: float = 0.0
    crawl_duration_s: float = 0.0

    @property
    def fetched(self) -> List[PageDocument]:
        return [p for p in self.pages if p.usable]

    @property
    def failed(self) -> List[PageDocument]:
        return [p for p in self.pages if not p.usable]


def classify_by_url(url: str, title: str = "", snippet: str = "") -> PageType:
    """Cheap, deterministic page classification from URL + title signals."""
    haystack = f"{urlparse(url).path.lower()} {title.lower()} {snippet.lower()}"
    segments = [s for s in urlparse(url).path.lower().split("/") if s]
    for segment in segments:
        if segment in _LOW_SIGNAL_SEGMENTS:
            return PageType.legal if segment in ("privacy", "terms", "legal") else PageType.other
    best: Tuple[int, PageType] = (0, PageType.other)
    for page_type, needles in _TYPE_SEGMENTS.items():
        for needle in needles:
            if needle in haystack:
                score = len(needle)
                if score > best[0]:
                    best = (score, PageType(page_type))
                break
    return best[1]


def _plan_terms(plan: ResearchPlan) -> Set[str]:
    context = " ".join([
        plan.objective,
        plan.subject,
        *plan.keywords[:40],
        *plan.sub_questions[:8],
        *plan.search_queries[:8],
    ]).lower()
    return {
        token for token in re.findall(r"[a-z0-9]{3,}", context)
        if token not in _PLAN_STOP_WORDS and not token.isdigit()
    }


def url_score(url: str, plan: ResearchPlan, anchor_text: str = "") -> float:
    """Frontier priority from both URL signals and the planned research question."""
    parsed = urlparse(url)
    path = parsed.path.lower()
    segments = [s for s in path.split("/") if s]
    anchor = (anchor_text or "").lower()
    score = 0.0

    if any(segment in _HIGH_SIGNAL_SEGMENTS for segment in segments) or any(
        segment in anchor for segment in _HIGH_SIGNAL_SEGMENTS
    ):
        score += 3.0
    if any(segment in _LOW_SIGNAL_SEGMENTS for segment in segments) or any(
        segment in anchor for segment in _LOW_SIGNAL_SEGMENTS
    ):
        score -= 4.0

    url_terms = set(re.findall(r"[a-z0-9]{3,}", " ".join(segments)))
    anchor_terms = set(re.findall(r"[a-z0-9]{3,}", anchor))
    terms = _plan_terms(plan)
    url_hits = url_terms & terms
    anchor_hits = anchor_terms & terms
    score += min(4.0, len(url_hits) * 1.25)
    score += min(5.0, len(anchor_hits) * 1.75)
    for wanted in plan.page_types[:6]:
        if wanted.value in path or wanted.value in anchor:
            score += 1.0

    depth = len(segments)
    score -= depth * 0.4
    if path in ("", "/"):
        score += 1.0  # the root page is usually a good overview
    if re.search(r"\.(jpg|jpeg|png|gif|webp|zip|gz|mp4|mp3)$", path):
        score -= 10.0
    if path.endswith(".pdf"):
        score += 2.0
    return score


class Crawler:
    def __init__(
        self,
        fetcher: Optional[Fetcher] = None,
        budget: Optional[CrawlBudget] = None,
        approved_hosts: Optional[Iterable[str]] = None,
        max_chars: Optional[int] = None,
        prefetched: Optional[Dict[str, PageDocument]] = None,
    ):
        self.refine = None
        self.prefetched = prefetched or {}
        self.fetcher = fetcher or Fetcher()
        self.budget = budget or CrawlBudget()
        self.approved_hosts = {
            h.lower() for h in (approved_hosts or [])
        }
        self.max_chars = max_chars or settings.deep_page_char_budget

    # ------------------------------------------------------------------
    def crawl(
        self,
        seeds: Sequence[str],
        plan: ResearchPlan,
        on_page=None,
        on_progress=None,
    ) -> CrawlOutcome:
        """Synchronous wrapper retained for existing API and CLI callers."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.acrawl(seeds, plan, on_page, on_progress))
        raise RuntimeError("Crawler.crawl cannot run inside an event loop; await Crawler.acrawl")

    async def acrawl(
        self,
        seeds: Sequence[str],
        plan: ResearchPlan,
        on_page=None,
        on_progress=None,
    ) -> CrawlOutcome:
        """Fetch a relevance-ranked frontier concurrently, then process it in order."""
        started = time.monotonic()
        outcome = CrawlOutcome()
        queue: List[Tuple[float, int, int, str, str]] = []
        sequence = itertools.count()
        seen: Set[str] = set()
        host_counts: Dict[str, int] = {}
        external_used = 0
        concurrency = max(1, min(8, int(self.budget.concurrency)))
        per_host_concurrency = max(1, min(concurrency, int(self.budget.max_concurrency_per_host)))
        plan_terms = _plan_terms(plan)

        def host_of(url: str) -> str:
            return urlparse(url).netloc.lower()

        def progress(event: str, **data) -> None:
            if not on_progress:
                return
            try:
                on_progress({"event": event, **data})
            except Exception:
                logger.debug("crawl progress callback failed", exc_info=True)

        def enqueue(
            url: str,
            depth: int,
            priority_bonus: float = 0.0,
            anchor_text: str = "",
            discovered: bool = True,
        ) -> bool:
            if public_fetch_guard_enabled() and not is_public_http_url(url):
                return False
            normalized = normalize_link(url, url)
            if not normalized:
                return False
            url = normalized
            key = _dedupe_key(url)
            if not key or key in seen or depth > self.budget.max_depth:
                return False
            if not looks_like_document(url):
                return False
            parsed = urlparse(url)
            path_segments = {part.lower() for part in parsed.path.split("/") if part}
            if path_segments & _ALWAYS_SKIP_SEGMENTS:
                return False
            query_keys = {key.lower() for key, _ in parse_qsl(parsed.query, keep_blank_values=True)}
            if discovered and query_keys & _PAGINATION_KEYS:
                return False
            low_signal = {
                "privacy", "terms", "legal", "cookies", "cookie", "press",
                "careers", "career", "jobs", "events", "webinars", "podcast",
            }
            if path_segments & low_signal:
                anchor_terms = set(re.findall(r"[a-z0-9]{3,}", anchor_text.lower()))
                if not (path_segments & plan_terms or anchor_terms & plan_terms):
                    return False

            host = host_of(url)
            external = bool(self.approved_hosts) and host not in self.approved_hosts
            score = url_score(url, plan, anchor_text) if discovered else 0.0
            if external:
                if not self.budget.follow_external:
                    return False
                if external_used >= self.budget.max_external + depth or host_counts.get(host, 0) >= 2:
                    return False
                # Cross-domain links should have a clear research signal.
                if discovered and score < 2.0:
                    return False

            seen.add(key)
            outcome.frontier_seen += 1
            heapq.heappush(
                queue,
                (-(score + priority_bonus), depth, next(sequence), url, anchor_text),
            )
            return True

        for rank, seed in enumerate(seeds):
            # Preserve user-supplied URLs and the discovery order ahead of child links.
            enqueue(seed, 0, priority_bonus=100 - rank, discovered=False)

        host_page_limit = max(1, int(self.budget.max_pages_per_host))
        reviewed = self.refine is None
        while queue or not reviewed:
            remaining = int(self.budget.max_pages) - outcome.pages_selected
            if remaining <= 0:
                outcome.budget_exhausted = bool(queue)
                break

            # Reserve at most one page. A follow-up shares all normal crawl guards,
            # duplicate tracking and host limits with the first pass.
            if not reviewed and (not queue or remaining == 1):
                reviewed = True
                for url in await asyncio.to_thread(self.refine):
                    self.approved_hosts.add(host_of(url))
                    enqueue(url, 0, priority_bonus=150, discovered=False)
            batch: List[Tuple[str, int, bool]] = []
            batch_hosts: Dict[str, int] = {}
            deferred: List[Tuple[float, int, int, str, str]] = []
            while queue and len(batch) < min(concurrency, remaining - int(not reviewed)):
                item = heapq.heappop(queue)
                _priority, depth, _order, url, _anchor = item
                host = host_of(url)
                if host_counts.get(host, 0) >= host_page_limit:
                    continue
                if batch_hosts.get(host, 0) >= per_host_concurrency:
                    deferred.append(item)
                    continue
                is_external = bool(self.approved_hosts) and host not in self.approved_hosts
                if is_external and (
                    host_counts.get(host, 0) >= 2
                    or external_used >= self.budget.max_external + depth
                ):
                    continue
                batch.append((url, depth, is_external))
                batch_hosts[host] = batch_hosts.get(host, 0) + 1
                host_counts[host] = host_counts.get(host, 0) + 1
                if is_external:
                    external_used += 1
            for item in deferred:
                heapq.heappush(queue, item)
            if not batch:
                if not reviewed:
                    continue
                break

            outcome.pages_selected += len(batch)
            outcome.pages_in_flight = len(batch)
            outcome.max_in_flight = max(outcome.max_in_flight, outcome.pages_in_flight)
            progress(
                "crawl_batch_started",
                pages_selected=outcome.pages_selected,
                pages_in_flight=outcome.pages_in_flight,
                frontier=outcome.frontier_seen,
            )
            for url, depth, is_external in batch:
                progress(
                    "page_started",
                    url=url,
                    depth=depth,
                    external=is_external,
                    pages_selected=outcome.pages_selected,
                    pages_in_flight=outcome.pages_in_flight,
                )

            fetch_started = time.monotonic()
            fetched = await asyncio.gather(
                *(asyncio.to_thread(self._fetch_one, url, depth, plan) for url, depth, _ in batch),
                return_exceptions=True,
            )
            outcome.fetch_duration_s += time.monotonic() - fetch_started
            outcome.pages_in_flight = 0

            documents: List[PageDocument] = []
            for (url, depth, _is_external), value in zip(batch, fetched):
                if isinstance(value, BaseException):
                    logger.warning("unexpected crawler failure for %s (%s)", url, type(value).__name__)
                    document = PageDocument(
                        url=url,
                        final_url=url,
                        status="failed",
                        error=f"unexpected fetch error: {type(value).__name__}",
                        depth=depth,
                        page_type=classify_by_url(url),
                    )
                    outcome.errors.append(f"{url}: {type(value).__name__}")
                else:
                    document = value
                documents.append(document)

            for document in documents:
                outcome.pages.append(document)
                outcome.max_depth_reached = max(outcome.max_depth_reached, document.depth)
                progress(
                    "page_completed",
                    url=document.url,
                    depth=document.depth,
                    status=document.status,
                    error=document.error,
                    pages_selected=outcome.pages_selected,
                    pages_in_flight=0,
                    pages_fetched=len(outcome.fetched),
                    pages_failed=len(outcome.failed),
                )
                if not document.usable:
                    continue
                if on_page:
                    try:
                        on_page(document)
                    except Exception as exc:
                        outcome.errors.append(
                            f"page callback failed for {document.url}: {type(exc).__name__}"
                        )
                        logger.exception("page callback failed for %s", document.url)

                if (document.depth >= self.budget.max_depth or document.origin in {"abstract", "encyclopedia"}
                        or document.scraper == "pypdf" or outcome.pages_selected >= self.budget.max_pages):
                    continue
                in_domain_added = 0
                for link in document.links[:60]:
                    if enqueue(
                        link,
                        document.depth + 1,
                        anchor_text=document.link_labels.get(link, ""),
                    ) and (not self.approved_hosts or host_of(link) in self.approved_hosts):
                        in_domain_added += 1

                if (document.depth == 0 and in_domain_added == 0 and self.budget.max_depth >= 1
                        and plan_terms & {"pricing", "products", "company", "plans", "cost", "price"}):
                    # JavaScript-only sites may expose no useful links in HTML.
                    root = document.final_url or document.url
                    host = host_of(root)
                    scheme = urlparse(root).scheme
                    for segment in ("pricing", "products", "product", "about", "docs"):
                        enqueue(f"{scheme}://{host}/{segment}", 1, priority_bonus=2.0)
                    try:
                        for discovered_url in discover_urls_for_host(root, max_urls=20):
                            enqueue(discovered_url, 1, priority_bonus=1.0)
                    except Exception as exc:
                        logger.debug("URL discovery failed for %s: %s", root, exc)

        outcome.external_used = external_used
        outcome.crawl_duration_s = time.monotonic() - started
        outcome.pages_in_flight = 0
        progress(
            "crawl_completed",
            pages_selected=outcome.pages_selected,
            pages_in_flight=0,
            pages_fetched=len(outcome.fetched),
            pages_failed=len(outcome.failed),
            pages_discovered=outcome.frontier_seen,
            depth_reached=outcome.max_depth_reached,
            concurrency_peak=outcome.max_in_flight,
            duration_s=round(outcome.crawl_duration_s, 3),
        )
        return outcome

    def _fetch_one(self, url: str, depth: int, plan: ResearchPlan) -> PageDocument:
        if url in self.prefetched:
            return self.prefetched[url].model_copy(deep=True)
        result: FetchResult = self.fetcher.fetch(url)

        if not result.ok:
            return PageDocument(
                url=url,
                final_url=result.final_url or url,
                status="failed",
                error=result.error or "fetch failed",
                depth=depth,
                scraper=result.scraper,
                page_type=classify_by_url(url),
            )

        if not result.html and (
            "pdf" in result.content_type.lower()
            or (result.final_url or url).lower().split("?", 1)[0].endswith(".pdf")
            or result.body.startswith(b"%PDF-")
        ):
            text, title, error = _extract_pdf_text(result.body, self.max_chars)
            if not text:
                return PageDocument(
                    url=url,
                    final_url=result.final_url or url,
                    status="skipped",
                    http_status=result.status,
                    error=error or "PDF has no extractable text; scanned PDFs need OCR",
                    depth=depth,
                    scraper="pdf",
                    page_type=PageType.article,
                )
            return PageDocument(
                url=url,
                final_url=result.final_url or url,
                status="fetched",
                http_status=result.status,
                title=title or url.rsplit("/", 1)[-1],
                text=text[:self.max_chars],
                markdown=text[:self.max_chars],
                depth=depth,
                scraper="pypdf",
                content_hash=content_hash(text),
                page_type=PageType.article,
                relevance=_relevance(text, title, plan),
            )

        if not result.html:
            # Not an HTML page (PDF/asset): record it without pretending we
            # read its contents.
            return PageDocument(
                url=url,
                final_url=result.final_url or url,
                status="skipped",
                http_status=result.status,
                depth=depth,
                scraper=result.scraper,
                error=f"unsupported content type {result.content_type or 'unknown'}",
                page_type=PageType.other,
            )

        parsed = parse_page(result.html, result.final_url or url)
        text = parsed.text[: self.max_chars]
        snippet = f"{parsed.description} {parsed.title}"
        page_type = classify_by_url(result.final_url or url, parsed.title, snippet)
        relevance = _relevance(text, f"{parsed.title} {snippet}", plan)

        return PageDocument(
            url=url,
            final_url=result.final_url or url,
            status="fetched",
            http_status=result.status,
            title=parsed.title or (result.final_url or url),
            description=parsed.description,
            text=text,
            markdown=parsed.markdown[: self.max_chars],
            links=parsed.links,
            link_labels=parsed.link_labels,
            depth=depth,
            scraper=result.scraper,
            content_hash=content_hash(text),
            page_type=page_type,
            relevance=relevance,
        )


def _extract_pdf_text(data: bytes, max_chars: int) -> tuple[str, str, Optional[str]]:
    if not data:
        return "", "", "PDF response contained no data"
    try:
        from io import BytesIO
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            try:
                if not reader.decrypt(""):
                    return "", "", "PDF is encrypted and cannot be read without a password"
            except Exception:
                return "", "", "PDF is encrypted and cannot be read without a password"

        title = str((reader.metadata.title if reader.metadata else "") or "").strip()
        chunks: list[str] = []
        total = 0
        for page in reader.pages[:60]:
            remaining = max_chars - total
            if remaining <= 0:
                break
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception:
                logger.info("could not extract text from one PDF page", exc_info=True)
                continue
            if page_text:
                page_text = page_text[:remaining]
                chunks.append(page_text)
                total += len(page_text)
        text = "\n\n".join(chunks).strip()
        if not text:
            return "", title, "PDF contains no extractable text; scanned PDFs need OCR"
        return text, title, None
    except Exception as exc:
        logger.info("PDF parsing failed (%s)", type(exc).__name__)
        return "", "", "PDF could not be parsed"


def _relevance(text: str, head: str, plan: ResearchPlan) -> float:
    """0..1 keyword coverage of a page against the plan."""
    keywords = [k for k in plan.keywords[:24] if len(k) > 2]
    if not keywords:
        return 0.0
    haystack = f"{head} {text[:4000]}".lower()
    hits = sum(1 for k in keywords if k in haystack)
    return round(min(1.0, hits / max(3, len(keywords) * 0.5)), 3)


def _dedupe_key(url: str) -> str:
    parsed = urlparse(url)
    path = re.sub(r"/+$", "", parsed.path or "/") or "/"
    query = urlencode(
        sorted(
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if not key.lower().startswith(("utm_", "gclid", "fbclid", "ref_", "mc_"))
        )
    )
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}?{query}"
