from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from urllib.parse import urlparse

from app.config import settings
from app.research import fetching
from app.research.crawler import CrawlBudget, Crawler, _dedupe_key
from app.research.fetching import FetchResult, Fetcher, normalize_link, parse_page
from app.research.models import ResearchPlan


class _StaticFetcher:
    def __init__(self, pages, delay=0):
        self.pages = pages
        self.delay = delay
        self._lock = threading.Lock()
        self.active = 0
        self.peak_active = 0
        self.peak_by_host = {}

    def fetch(self, url):
        host = urlparse(url).netloc
        with self._lock:
            self.active += 1
            self.peak_active = max(self.peak_active, self.active)
            self.peak_by_host[host] = max(self.peak_by_host.get(host, 0), sum(
                1 for active_host in getattr(self, "_active_hosts", []) if active_host == host
            ) + 1)
            if not hasattr(self, "_active_hosts"):
                self._active_hosts = []
            self._active_hosts.append(host)
        try:
            if self.delay:
                time.sleep(self.delay)
            body = self.pages.get(url)
            if body is None:
                return FetchResult(url=url, ok=False, error="missing test page")
            return FetchResult(
                url=url,
                ok=True,
                status=200,
                html=body,
                final_url=url,
                content_type="text/html; charset=utf-8",
            )
        finally:
            with self._lock:
                self.active -= 1
                self._active_hosts.remove(host)


def _html(body="Research evidence.", links=""):
    return f"<html><head><title>Research page</title></head><body><h1>Research</h1><p>{body}</p>{links}</body></html>"


def test_crawler_runs_parallel_with_global_and_per_host_bounds():
    hosts = ["a.example", "a.example", "a.example", "b.example", "b.example", "c.example"]
    urls = [f"https://{host}/page-{index}" for index, host in enumerate(hosts)]
    fetcher = _StaticFetcher({url: _html() for url in urls}, delay=0.04)
    crawler = Crawler(
        fetcher=fetcher,
        budget=CrawlBudget(
            max_pages=6,
            max_depth=0,
            max_pages_per_host=10,
            concurrency=3,
            max_concurrency_per_host=2,
        ),
        approved_hosts={"a.example", "b.example", "c.example"},
    )

    outcome = crawler.crawl(urls, ResearchPlan(subject="research"))

    assert len(outcome.pages) == 6
    assert outcome.max_in_flight == 3
    assert fetcher.peak_active == 3
    assert max(fetcher.peak_by_host.values()) <= 2
    assert outcome.pages_in_flight == 0
    assert outcome.pages_selected == 6
    assert outcome.fetch_duration_s > 0


def test_frontier_dedupes_tracking_and_query_order_but_keeps_real_variants():
    parsed = parse_page(
        """<html><body>
        <a href="/pricing?b=2&amp;a=1&amp;utm_source=menu">Pricing</a>
        <a href="/pricing?a=1&amp;b=2">See all pricing options for teams</a>
        </body></html>""",
        "https://a.example/",
    )
    expected = "https://a.example/pricing?a=1&b=2"
    assert parsed.links == [expected]
    assert parsed.link_labels[expected] == "See all pricing options for teams"
    assert normalize_link("/pricing?utm_source=ad&b=2&a=1", "https://a.example/") == expected
    assert _dedupe_key("https://a.example/product?id=1") != _dedupe_key("https://a.example/product?id=2")
    assert _dedupe_key("https://a.example/Product") != _dedupe_key("https://a.example/product")


def test_crawler_skips_pagination_and_honors_depth_and_page_budget():
    root = "https://a.example/"
    pricing = "https://a.example/pricing?a=1&b=2"
    pages = {
        root: _html(
            links=(
                '<a href="/pricing?b=2&amp;a=1">Pricing details</a>'
                '<a href="/pricing?a=1&amp;b=2&amp;utm_source=x">Pricing details</a>'
                '<a href="/pricing?page=2">Pricing page 2</a>'
            )
        ),
        pricing: _html("Plan price and product details."),
    }
    crawler = Crawler(
        fetcher=_StaticFetcher(pages),
        budget=CrawlBudget(max_pages=2, max_depth=1, concurrency=3),
        approved_hosts={"a.example"},
    )

    outcome = crawler.crawl([root], ResearchPlan(subject="pricing"))

    assert [page.url for page in outcome.pages] == [root, pricing]
    assert outcome.pages_selected == 2
    assert outcome.max_depth_reached == 1
    assert not outcome.budget_exhausted


def test_crawler_keeps_failures_and_reports_when_page_budget_stops_frontier():
    urls = [f"https://a.example/page-{index}" for index in range(3)]
    crawler = Crawler(
        fetcher=_StaticFetcher({}),
        budget=CrawlBudget(max_pages=2, max_depth=0, concurrency=2),
        approved_hosts={"a.example"},
    )

    outcome = crawler.crawl(urls, ResearchPlan(subject="research"))

    assert len(outcome.pages) == 2
    assert all(page.status == "failed" for page in outcome.pages)
    assert len(outcome.failed) == 2
    assert outcome.budget_exhausted
    assert outcome.pages_in_flight == 0


def test_fetcher_bounds_same_host_requests_across_instances(monkeypatch):
    monkeypatch.setattr(settings, "deep_max_concurrency_per_host", 2)
    lock = threading.Lock()
    active = 0
    peak = 0

    class _Session:
        headers = {}

        def get(self, url, **_kwargs):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(peak, active)
            try:
                time.sleep(0.04)
                return SimpleNamespace(
                    url=url,
                    headers={"Content-Type": "text/html"},
                    status_code=200,
                    is_redirect=False,
                    is_permanent_redirect=False,
                    text="<html><body>ok</body></html>",
                )
            finally:
                with lock:
                    active -= 1

        def close(self):
            pass

    monkeypatch.setattr(Fetcher, "_new_session", lambda _self: _Session())
    first = Fetcher(max_retries=1, respect_robots=False, per_host_delay=0)
    second = Fetcher(max_retries=1, respect_robots=False, per_host_delay=0)
    urls = [f"https://shared.example/page-{index}" for index in range(8)]
    fetchers = [first] * 4 + [second] * 4

    try:
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda pair: pair[0].fetch(pair[1]), zip(fetchers, urls)))
    finally:
        first.close()
        second.close()

    assert all(result.ok for result in results)
    assert peak == 2


def test_fetcher_retries_timeout_then_succeeds(monkeypatch):
    monkeypatch.setattr(fetching.time, "sleep", lambda _seconds: None)

    class _Session:
        headers = {}

        def __init__(self):
            self.calls = 0

        def get(self, url, **kwargs):
            assert kwargs["timeout"] == 0.2
            self.calls += 1
            if self.calls == 1:
                raise TimeoutError("test timeout")
            return SimpleNamespace(
                url=url,
                headers={"Content-Type": "text/html"},
                status_code=200,
                is_redirect=False,
                is_permanent_redirect=False,
                text="<html><body>ok</body></html>",
            )

        def close(self):
            pass

    session = _Session()
    monkeypatch.setattr(Fetcher, "_new_session", lambda _self: session)
    fetcher = Fetcher(timeout=0.2, max_retries=2, respect_robots=False, per_host_delay=0)
    try:
        result = fetcher.fetch("https://retry.example/page")
    finally:
        fetcher.close()

    assert result.ok
    assert session.calls == 2
