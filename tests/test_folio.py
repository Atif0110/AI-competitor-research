from types import SimpleNamespace

import pytest

from app.config import settings
from app.research import discovery
from app.research.brief import rank, supported
from app.research.models import ResearchPlan, ResearchRequest, ResearchSection, SearchHit
from app.research.pipeline import DeepResearchPipeline
from app.research.sources import DuckDuckGoSearch, NullSearch
from app.storage.documents import DocumentStore


def paper():
    return discovery._abstract(
        "https://doi.org/10.1234/study", "Urban tree cover and heat",
        "The introduction provides context for the city survey. "
        "We find that urban tree cover reduced summer heat by 15% in the sample. "
        "The study included twelve districts.", 2023, "Crossref",
    )


class Model:
    provider_name = "groq"

    def __init__(self, reply):
        self.calls = 0
        self.reply = reply

    def complete(self, *_args):
        self.calls += 1
        return self.reply


@pytest.fixture()
def run_paper(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "deep_search_enabled", True)
    monkeypatch.setattr(settings, "deep_llm_enabled", True)
    monkeypatch.setattr(discovery, "crossref", lambda *_: [paper()])
    monkeypatch.setattr(discovery, "arxiv", lambda *_: [paper()])
    monkeypatch.setattr("app.research.crawler.Fetcher.fetch", lambda *_: pytest.fail("refetched abstract"))
    store = DocumentStore(f"sqlite:///{tmp_path}/research.sqlite")
    def run(model, **kw):
        pipeline = DeepResearchPipeline(documents=store, reviews=object(), llm=model)
        result = pipeline.run(ResearchRequest(
            mode="topic", topic="urban tree cover", search_scope="papers",
            max_depth=2, question="How does urban tree cover affect heat?", **kw))
        assert result.status == "completed"
        assert result.coverage.abstracts == 1
        assert result.coverage.search_queries == 2
        assert result.citations[0].heading == "Abstract · Crossref · 2023"
        assert result.findings and "15%" in result.findings[0]
        saved = pipeline.load(result.run_id)
        assert saved.findings == result.findings
        assert saved.gaps == result.gaps
        return result
    return run


def test_zero_token_run_with_configured_model(run_paper):
    model = Model("Unsupported [S9]")
    result = run_paper(model, use_llm=False)
    assert model.calls == result.coverage.llm_calls == 0
    assert not result.coverage.llm_enabled
    assert "[S9]" not in result.report_markdown


@pytest.mark.parametrize("reply,accepted", [
    ("Urban tree cover reduced summer heat by 15% [S1]", True),
    ("Urban tree cover reduced summer heat by 95% [S1]", False),
    ("Urban heat declined [S5]", False),
    ("Urban heat declined [S1]\nA claim without a citation", False),
])
def test_only_one_summary_and_reject_bad_citations(run_paper, reply, accepted):
    model = Model(reply)
    result = run_paper(model, use_llm=True, summary_only=True)
    assert model.calls == 1
    assert (result.coverage.answer_method == "synthesis") == accepted
    assert (reply in result.report_markdown) == accepted


def test_numbers_must_appear_in_the_cited_passage():
    assert not supported("Yield increased 44% [S1]", {"S1": "Yield fell 4%", "S2": "Yield increased 44%"})


def test_retrieval_skips_boilerplate_and_duplicate_passages():
    text = "Subscribe to our newsletter. The retrieval-augmented system improved search quality [S99]."
    sections = [ResearchSection(content=text, source_ref=ref) for ref in ("S1", "S2")]
    hits = rank("retrieval augmented search", sections)
    assert len(hits) == 1
    assert "improved" in hits[0].text and "[S99]" not in hits[0].text
    assert not rank("airport parking costs", sections)


def test_disabled_search_and_empty_budgets_issue_no_queries():
    plan = ResearchPlan(objective="urban trees")
    assert not discovery.discover(plan, NullSearch(), "papers", 3).attempts
    assert not discovery.discover(plan, DuckDuckGoSearch(), "papers", 0).attempts


def test_web_fallback_uses_article_intro_and_keeps_title(monkeypatch):
    row = {"title": "Urban heat island", "extract": paper().text, "index": 1}
    monkeypatch.setattr(discovery, "_get", lambda *_a, **_kw: SimpleNamespace(
        json=lambda: {"query": {"pages": [row]}}))
    backend = DuckDuckGoSearch()
    monkeypatch.setattr(backend, "search", lambda *_: [])
    out = discovery.discover(ResearchPlan(objective="urban heat"), backend, "web", 2)
    assert out.urls == ["https://en.wikipedia.org/wiki/Urban_heat_island"]
    assert out.prefetched[out.urls[0]].origin == "encyclopedia"
    assert out.notices


def test_selects_distinct_hosts_before_sibling_pages():
    hits = [SearchHit(url=f"https://{url}") for url in ("a.org/1", "a.org/2", "b.org/3")]
    backend = SimpleNamespace(available=True, name="fake", search=lambda *_: hits)
    out = discovery.discover(ResearchPlan(objective="heat"), backend, "web", 2)
    assert out.urls == ["https://a.org/1", "https://b.org/3"]


def test_crossref_rejects_title_only_hits_and_strips_jats(monkeypatch):
    data = {"message": {"items": [
        {"title": ["Title only"], "DOI": "10.1234/test"},
        {"title": ["Heat"], "DOI": "10.1234/heat",
         "abstract": "&lt;jats:p&gt;" + paper().text + "&lt;/jats:p&gt;"},
    ]}}
    monkeypatch.setattr(discovery, "_get", lambda *_a, **_kw: SimpleNamespace(json=lambda: data))
    docs = [d for d in discovery.crossref("heat", 2) if d]
    assert len(docs) == 1 and docs[0].text == paper().text


def test_web_fallback_keeps_matching_research_and_respects_budget(monkeypatch):
    backend = DuckDuckGoSearch()
    monkeypatch.setattr(backend, "search", lambda *_: [])
    irrelevant = paper().model_copy(update={"title": "Plant genetics", "url": "https://doi.org/10.1234/other"})
    weak = paper().model_copy(update={"text": "Urban tree cover helps birds.", "url": "https://doi.org/10.1234/birds"})
    intro = paper().model_copy(update={"origin": "encyclopedia", "url": "https://en.wikipedia.org/wiki/Heat"})
    monkeypatch.setattr(discovery, "crossref", lambda *_: [irrelevant, weak, paper(), paper()])
    monkeypatch.setattr(discovery, "wikipedia", lambda *_: [intro])
    plan = ResearchPlan(objective="How does urban tree cover reduce heat in cities?")
    out = discovery.discover(plan, backend, "web", 2)
    assert out.urls == [paper().url, intro.url]
    assert discovery.discover(plan, backend, "web", 4).urls == [paper().url, intro.url]
    assert "Crossref" in out.attempts
    assert discovery.discover(plan, backend, "web", 1).urls == [paper().url]
    plan.seed_urls = ["https://example.org/"]
    assert "Crossref" not in discovery.discover(plan, backend, "web", 1).attempts
