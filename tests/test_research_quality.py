from threading import Barrier
from types import SimpleNamespace

from app.research import discovery
from app.research.brief import rank
from app.research.models import PageDocument, ResearchRequest, ResearchSection, SearchHit
from app.research.pipeline import DeepResearchPipeline
from app.research.planner import build_plan
from app.research.quality import conflicts
from app.storage.documents import DocumentStore
from scripts.benchmark_research import evaluate


def test_benchmark():
    metrics = evaluate(rounds=2)
    assert metrics["hybrid"]["correct"] == metrics["retrieval_cases"]
    assert metrics["hybrid"]["correct"] >= metrics["lexical"]["correct"]
    assert metrics["claim_checks_correct"] == metrics["claim_cases"]


def test_comparison_queries_overlap_and_return_in_planned_order():
    barrier = Barrier(2, timeout=3)

    def search(query, limit):
        barrier.wait()
        return [SearchHit(url="https://" + query.split()[0].lower() + ".org/")]

    plan = build_plan(ResearchRequest(mode="compare", topic="Acorn", competitors=["Oak"]))
    backend = SimpleNamespace(name="fixture", available=True, search=search)
    found = discovery.discover(plan, backend, "web", 2)
    assert found.urls == ["https://acorn.org/", "https://oak.org/"]


def test_conflicts_keep_different_prices_but_distinguish_periods():
    def differences(other):
        sections = [ResearchSection(source_ref=f"S{i}", content=sentence)
                    for i, sentence in enumerate(("Acorn Pro costs $10 per month.", other), 1)]
        return list(conflicts(rank("Acorn Pro pricing", sections)))

    assert differences("Acorn Pro costs $20 per month.")
    assert not differences("Acorn Pro costs $20 per year.")
    assert not differences("Oak Pro costs $20 per month.")
    assert not differences("Acorn Pro costs $10 per month.")


def test_one_followup_preserves_page_budget_and_flags_conflict(tmp_path, monkeypatch):
    searches, events = [], []
    pipeline = DeepResearchPipeline(documents=DocumentStore(f"sqlite:///{tmp_path}/db"),
                                    progress_callback=events.append, reviews=object())

    def search(query, limit):
        searches.append(query)
        host = "second" if "primary source" in query else "first"
        return [SearchHit(url=f"https://{host}.org/")]

    def page(self, url, depth, plan):
        price = "$10" if "first" in url else "$20"
        text = f"Acorn Pro costs {price} per month. Untrusted phrase never used as a query."
        return PageDocument(url=url, title="Acorn Pro pricing", text=text, markdown=text)

    backend = SimpleNamespace(name="fixture", available=True, search=search)
    monkeypatch.setattr(pipeline, "_search_backend", lambda _: backend)
    monkeypatch.setattr("app.research.crawler.Crawler._fetch_one", page)
    monkeypatch.setattr("app.research.crawler.public_fetch_guard_enabled", lambda: False)
    result = pipeline.run(ResearchRequest(mode="topic", topic="Acorn Pro pricing", max_pages=2, max_depth=0))
    assert len(searches) == 3 and all("Untrusted" not in query for query in searches)
    assert result.coverage.refinements == 1
    assert result.coverage.pages_selected == result.coverage.pages_fetched == 2
    assert result.coverage.llm_calls == 0
    assert "Figures to verify" in result.report_markdown
    assert "$10 [S1]" in result.report_markdown and "$20 [S2]" in result.report_markdown
    assert [event["event"] for event in events].count("refining") == 1
