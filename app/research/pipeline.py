"""Deep research pipeline.

    plan -> (search) -> crawl -> classify -> extract -> synthesise -> persist

Design rules that matter for reliability:

* **Incremental persistence.** Pages, sections and facts are written as they
  are produced, so a crashed run keeps everything it already proved and a
  re-run with the same ``run_id`` resumes instead of starting over.
* **Evidence before prose.** The report is written last, from stored
  sections, so no claim can exist without a page behind it.
* **No provider key is still a real run.** Planning, crawling, sectioning,
  fact extraction and the report all have deterministic paths.
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from typing import Callable, Dict, List, Optional, Sequence
from urllib.parse import urlparse

from app.config import settings
from app.research.crawler import CrawlBudget, Crawler
from app.research.discovery import Discovery, discover
from app.research.extract import FactExtractor, ReviewExtractor, build_sections, classify_page
from app.research.fetching import Fetcher
from app.research.models import (
    Citation,
    DeepResearchResult,
    PageDocument,
    PageType,
    ResearchCoverage,
    ResearchMode,
    ResearchPlan,
    ResearchRequest,
    ResearchStatus,
)
from app.research.planner import build_plan
from app.research.sources import SearchBackend, build_search
from app.research.synthesis import synthesize
from app.storage.db import OfferStore
from app.storage.documents import DocumentStore
from app.storage.vector import ReviewStore

logger = logging.getLogger(__name__)


class DeepResearchPipeline:
    def __init__(
        self,
        documents: Optional[DocumentStore] = None,
        reviews: Optional[ReviewStore] = None,
        llm=None,
        progress_callback: Optional[Callable[[dict], None]] = None,
        store: Optional[OfferStore] = None,
    ):
        self.documents = documents or DocumentStore()
        self.reviews = reviews or ReviewStore()
        self.llm = llm
        self.store = store
        self.progress_callback = progress_callback
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @property
    def _provider(self) -> str:
        return getattr(self.llm, "provider_name", "demo") if self.llm else "demo"

    def _progress(self, event: str, **data) -> None:
        if not self.progress_callback:
            return
        payload = {
            "event": event,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **data,
        }
        try:
            self.progress_callback(payload)
        except Exception:
            logger.debug("progress callback failed", exc_info=True)

    # ------------------------------------------------------------------
    def run(
        self,
        request: ResearchRequest,
        run_id: Optional[str] = None,
    ) -> DeepResearchResult:
        if self.llm and hasattr(self.llm, "usage_scope"):
            with self.llm.usage_scope():
                return self._run_with_usage_scope(request, run_id)
        return self._run_with_usage_scope(request, run_id)

    def _run_with_usage_scope(
        self,
        request: ResearchRequest,
        run_id: Optional[str] = None,
    ) -> DeepResearchResult:
        run_id = run_id or uuid.uuid4().hex[:12]
        started = time.monotonic()
        errors: List[str] = []

        if request.mode == ResearchMode.url and not request.url:
            request.mode = ResearchMode.topic

        model = self.llm if request.use_llm and settings.deep_llm_enabled and self._provider != "demo" else None
        extraction_model = None if request.summary_only else model
        plan = build_plan(
            request,
            llm=extraction_model,
            max_pages=request.max_pages,
            max_depth=request.max_depth,
        )
        title = plan.subject or request.question or (request.url or "Research run")

        self.documents.create_run(
            run_id,
            request.mode.value,
            plan.objective,
            request.url,
            title,
        )
        self.documents.update_run(run_id, plan=plan)

        result = DeepResearchResult(
            run_id=run_id,
            status=ResearchStatus.running,
            mode=request.mode,
            request=request,
            question=plan.objective,
            plan=plan,
        )

        self._progress(
            "run_started",
            run_id=run_id,
            mode=request.mode.value,
            subject=plan.subject,
            planner=plan.planner,
        )

        fetcher = Fetcher()
        search = self._search_backend(request)
        source_counter = {"n": 0}

        def next_ref() -> str:
            with self._lock:
                source_counter["n"] += 1
                return f"S{source_counter['n']}"

        try:
            seed_urls = list(plan.seed_urls)
            discovery = Discovery()
            if request.use_search and search.available:
                discovery = discover(plan, search, request.search_scope, min(12, plan.max_pages - len(seed_urls)))
                seed_urls.extend(discovery.urls)

            external_seeds = {
                urlparse(url).netloc.lower()
                for url in seed_urls
                if urlparse(url).netloc
            }
            budget = CrawlBudget.from_plan(
                plan,
                {
                    "max_pages": request.max_pages,
                    "max_depth": request.max_depth,
                    "follow_external": request.follow_external,
                },
            )
            crawler = Crawler(
                fetcher=fetcher,
                budget=budget,
                approved_hosts=external_seeds,
                prefetched=discovery.prefetched,
            )

            coverage_pages = 0
            coverage_failed = 0
            total_chars = 0
            extraction_duration = 0.0
            processed_urls = set()
            ref_by_url: Dict[str, str] = {}

            def _handle_page(document: PageDocument) -> None:
                nonlocal coverage_pages, coverage_failed, total_chars
                ref = ref_by_url.get(document.url) or next_ref()
                ref_by_url[document.url] = ref
                document.source_ref = ref
                document.page_type = classify_page(document)
                page_id = self.documents.save_page(run_id, document)

                sections = build_sections(document, run_id, page_id, ref)
                self.documents.save_sections(run_id, sections)
                result.sections.extend(sections)
                total_chars += len(document.text)

                facts = self._extract_facts(document, plan, page_id, ref, extraction_model)
                self.documents.save_facts(run_id, facts)
                result.facts.extend(facts)

                if request.extract_reviews and extraction_model:
                    self._store_reviews(document)

                coverage_pages += 1
                processed_urls.add(document.url)
                self._progress(
                    "page_processed",
                    run_id=run_id,
                    url=document.url,
                    ref=ref,
                    page_type=document.page_type.value,
                    sections=len(sections),
                    facts=len(facts),
                    relevance=document.relevance,
                    pages=coverage_pages,
                )

            def handle_page(document: PageDocument) -> None:
                nonlocal extraction_duration
                extraction_started = time.monotonic()
                try:
                    _handle_page(document)
                finally:
                    extraction_duration += time.monotonic() - extraction_started

            def crawl_progress(event: dict) -> None:
                kind = event.get("event", "crawl_progress")
                details = {key: value for key, value in event.items() if key != "event"}
                self._progress(kind, run_id=run_id, **details)

            self._progress(
                "crawl_started",
                run_id=run_id,
                seeds=len(seed_urls),
                max_pages=budget.max_pages,
                max_depth=budget.max_depth,
            )

            refinements = 0

            def refine():
                from app.research.brief import rank
                from app.research.quality import conflicts

                nonlocal refinements
                picks = rank(plan.objective, result.sections)
                hosts = {urlparse(s.url).hostname for s in result.sections
                         if any(s.source_ref == p.ref for p in picks)}
                missing = None
                if plan.comparison:
                    for subject in [plan.subject, *request.competitors]:
                        pattern = re.compile(r"(?<!\w)" + re.escape(subject) + r"(?!\w)", re.I)
                        if not any(pattern.search(p.title + " " + p.text) for p in picks):
                            missing = subject
                            break
                if missing:
                    reason = "a comparison subject was missing"
                elif any(conflicts(picks)):
                    reason = "figures differed"
                elif len(hosts) < 2:
                    reason = "fewer than two sites provided relevant passages"
                else:
                    return []
                # Never pass scraped text back to a search engine.
                query = f"{missing or ''} {plan.objective[:240]} primary source data".strip()
                self._progress("refining", run_id=run_id)
                refinements += 1
                discovery.attempts.append(search.name)
                discovery.notices.append(f"Ran a follow-up search because {reason}.")
                try:
                    hits = search.search(query, 5)
                    urls = [hit.url for hit in hits if hit.url not in seed_urls]
                    return sorted(urls, key=lambda url: urlparse(url).hostname in hosts)
                except Exception:
                    discovery.notices.append("Follow-up search unavailable. Kept the original sources.")
                    return []

            if (request.use_search and search.available and request.search_scope == "web"
                    and request.mode != ResearchMode.url and budget.max_pages > max(1, len(plan.seed_urls))):
                crawler.refine = refine

            outcome = crawler.crawl(
                seed_urls,
                plan,
                on_page=handle_page,
                on_progress=crawl_progress,
            )
            coverage_pages = len(outcome.fetched)
            coverage_failed = sum(p.status == "failed" for p in outcome.pages)
            if any(p.origin == "encyclopedia" for p in outcome.fetched):
                discovery.notices.append("Wikipedia coverage is limited to article introductions.")
            if coverage_pages and all(p.origin == "encyclopedia" for p in outcome.fetched):
                discovery.notices.append("Only Wikipedia returned readable text. Verify with primary sources.")
            errors.extend(outcome.errors)
            for document in outcome.pages:
                if document.usable and document.url in processed_urls:
                    continue  # already persisted by handle_page
                if not document.source_ref:
                    # A callback failure must not discard a successfully
                    # fetched page; failed/skipped pages are citable too.
                    document.source_ref = next_ref()
                self.documents.save_page(run_id, document)

            result.coverage = ResearchCoverage(
                pages_discovered=outcome.frontier_seen,
                pages_selected=outcome.pages_selected,
                pages_fetched=coverage_pages,
                pages_failed=coverage_failed,
                pages_skipped=len(
                    [p for p in outcome.pages if p.status == "skipped"]
                ),
                pages_in_flight=outcome.pages_in_flight,
                crawl_depth_reached=outcome.max_depth_reached,
                crawl_concurrency_peak=outcome.max_in_flight,
                crawl_duration_s=round(outcome.crawl_duration_s, 3),
                fetch_duration_s=round(outcome.fetch_duration_s, 3),
                extraction_duration_s=round(extraction_duration, 3),
                external_sources=outcome.external_used,
                search_queries=len(discovery.attempts),
                refinements=refinements,
                abstracts=sum(p.origin == "abstract" for p in outcome.fetched),
                notices=discovery.notices,
                sections=len(result.sections),
                facts=len(result.facts),
                characters=total_chars,
                search_backend=", ".join(dict.fromkeys(discovery.attempts)) or "none",
                budget_exhausted=outcome.budget_exhausted,
                llm_enabled=model is not None,
                provider=self._provider if model else None,
            )

            result.citations = self.documents.citations_for_run(run_id)
            result.pages = self.documents.pages_for_run(run_id)

            self._progress("synthesizing", run_id=run_id)
            synthesis_started = time.monotonic()
            synthesis = synthesize(result, client=model)
            result.coverage.synthesis_duration_s = round(
                time.monotonic() - synthesis_started, 3
            )
            result.findings = synthesis.findings
            result.gaps = synthesis.gaps
            result.report_markdown = synthesis.report_markdown
            # Re-read sections from storage so citations reflect what chat will
            # actually retrieve.
            result.sections = self.documents.sections_for_run(run_id)
            result.citations = self.documents.citations_for_run(run_id)

            status = ResearchStatus.completed
            if coverage_pages == 0:
                status = ResearchStatus.failed
                errors.append("no pages could be fetched for this run")
            elif (
                outcome.errors or not result.sections or not result.findings
                or coverage_failed >= coverage_pages
                or (request.search_scope == "web" and all(
                    p.origin in {"abstract", "encyclopedia"} for p in outcome.fetched
                ))
                or self._is_incomplete(coverage_pages, coverage_failed, outcome.budget_exhausted)
            ):
                status = ResearchStatus.partial

            result.status = status
            result.errors = errors
            result.duration_s = round(time.monotonic() - started, 2)
            llm_end = model.telemetry() if model and hasattr(model, "telemetry") else {}
            result.coverage.duration_s = result.duration_s
            result.coverage.llm_calls = int(llm_end.get("calls", 0))
            result.coverage.estimated_tokens = int(llm_end.get("estimated_tokens", 0))
            result.coverage.provider = llm_end.get("provider") or result.coverage.provider
            result.coverage.provider_attempts = int(llm_end.get("provider_attempts", 0))
            result.coverage.providers_attempted = list(llm_end.get("providers_attempted", []))
            result.coverage.providers_used = list(llm_end.get("providers_used", []))
            result.coverage.provider_fallbacks = list(llm_end.get("fallback_routes", []))

            self.documents.update_run(
                run_id,
                status=status.value,
                coverage={**result.coverage.model_dump(), "findings": result.findings,
                          "gaps": [gap.model_dump() for gap in result.gaps]},
                report_markdown=result.report_markdown,
                error="; ".join(errors[:5]) if errors else None,
            )
            self._progress(
                "run_completed",
                run_id=run_id,
                status=status.value,
                pages=result.coverage.pages_fetched,
                sections=result.coverage.sections,
                facts=result.coverage.facts,
                duration_s=result.duration_s,
            )
            return result

        except Exception as exc:
            logger.exception("deep research run %s failed", run_id)
            result.status = ResearchStatus.failed
            result.errors = errors + [str(exc)]
            result.duration_s = round(time.monotonic() - started, 2)
            llm_end = model.telemetry() if model and hasattr(model, "telemetry") else {}
            result.coverage.duration_s = result.duration_s
            result.coverage.llm_calls = int(llm_end.get("calls", 0))
            result.coverage.estimated_tokens = int(llm_end.get("estimated_tokens", 0))
            result.coverage.provider = llm_end.get("provider") or result.coverage.provider
            result.coverage.provider_attempts = int(llm_end.get("provider_attempts", 0))
            result.coverage.providers_attempted = list(llm_end.get("providers_attempted", []))
            result.coverage.providers_used = list(llm_end.get("providers_used", []))
            result.coverage.provider_fallbacks = list(llm_end.get("fallback_routes", []))
            self.documents.update_run(
                run_id,
                status=ResearchStatus.failed.value,
                coverage=result.coverage.model_dump(),
                error=str(exc)[:500],
            )
            self._progress("run_failed", run_id=run_id, error=str(exc)[:300])
            return result
        finally:
            fetcher.close()

    # ------------------------------------------------------------------
    @staticmethod
    def _is_incomplete(
        pages_fetched: int,
        pages_failed: int,
        budget_exhausted: bool,
    ) -> bool:
        """Decide whether a run deserves the ``partial`` label.

        A single 404 is normal crawling noise and stays ``completed``; the
        label is reserved for runs that visibly missed evidence.
        """
        if pages_fetched <= 0:
            return True
        if pages_fetched >= 3 and pages_failed >= max(2, pages_fetched // 2):
            return True
        # An exhausted budget means the frontier was still full of candidates.
        return bool(budget_exhausted) and pages_fetched <= 1

    # ------------------------------------------------------------------
    def _search_backend(self, request: ResearchRequest) -> SearchBackend:
        if not (request.use_search and settings.deep_search_enabled):
            from app.research.sources import NullSearch

            return NullSearch()
        return build_search(True)

    def _extract_facts(
        self,
        document: PageDocument,
        plan: ResearchPlan,
        page_id: Optional[int],
        source_ref: str,
        model,
    ):
        extractor = FactExtractor(
            client=model,
            enabled=settings.deep_llm_enabled and document.page_type != PageType.legal,
        )
        return extractor.extract(document, plan, page_id, source_ref)

    def _store_reviews(self, document: PageDocument) -> None:
        extractor = ReviewExtractor(client=self.llm, enabled=settings.deep_llm_enabled)
        reviews = extractor.extract(document)
        if not reviews:
            return
        for review in reviews:
            try:
                self.reviews.add(review)
            except Exception:
                logger.debug("could not store review", exc_info=True)

    # ------------------------------------------------------------------
    def load(self, run_id: str) -> Optional[DeepResearchResult]:
        """Rebuild a stored run so the API and chat share one shape."""
        run = self.documents.get_run(run_id)
        if not run:
            return None
        plan_data = run.get("plan") or {}
        try:
            plan = ResearchPlan.model_validate(plan_data)
        except Exception:
            logger.debug("stored plan for %s is unusable", run_id, exc_info=True)
            plan = ResearchPlan()
        coverage_data = run.get("coverage") or {}
        try:
            coverage = ResearchCoverage.model_validate(coverage_data)
        except Exception:
            coverage = ResearchCoverage()

        request = ResearchRequest(
            mode=_safe_mode(run.get("mode")),
            url=run.get("target_url"),
            question=run.get("question") or "",
        )
        try:
            status = ResearchStatus(run.get("status") or "completed")
        except ValueError:
            status = ResearchStatus.completed

        return DeepResearchResult(
            run_id=run_id,
            status=status,
            mode=request.mode,
            request=request,
            question=run.get("question") or "",
            plan=plan,
            sections=self.documents.sections_for_run(run_id),
            facts=self.documents.facts_for_run(run_id),
            citations=self.documents.citations_for_run(run_id),
            report_markdown=run.get("report_markdown") or "",
            coverage=coverage,
            findings=coverage_data.get("findings", []),
            gaps=coverage_data.get("gaps", []),
            pages=self.documents.pages_for_run(run_id),
            errors=[run["error"]] if run.get("error") else [],
            duration_s=coverage.duration_s,
        )


def _safe_mode(value) -> ResearchMode:
    try:
        return ResearchMode(str(value or "url"))
    except ValueError:
        return ResearchMode.url
