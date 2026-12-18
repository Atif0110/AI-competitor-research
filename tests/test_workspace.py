from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import time

import pytest
from fastapi.testclient import TestClient

from app import api
from app.config import settings
from app.research import discovery
from app.research.models import ResearchRequest
from app.research.pipeline import DeepResearchPipeline
from app.research.workspace import Workspace
from app.storage.documents import DocumentStore


@pytest.fixture
def pipeline(tmp_path, monkeypatch):
    for key, value in (("api_key_required", False), ("public_workspace_mode", False),
                       ("research_rate_limit_per_minute", 100), ("deep_search_enabled", True),
                       ("scheduler_autostart", False)):
        monkeypatch.setattr(settings, key, value)
    monkeypatch.setattr(api, "_rate_window", OrderedDict())
    monkeypatch.setattr(api, "public_fetch_guard_enabled", lambda: False)
    monkeypatch.setattr("app.research.crawler.public_fetch_guard_enabled", lambda: False)
    db = DocumentStore(f"sqlite:///{tmp_path}/test.sqlite")
    worker = DeepResearchPipeline(documents=db, reviews=object())
    monkeypatch.setattr(api, "_deep_pipeline", lambda: worker)
    monkeypatch.setattr(discovery, "crossref", lambda *_: [discovery._abstract(
        "https://doi.org/10.1100/test", "Workforce trends",
        "The workforce of the surveyed firms grew by 12% over the first year. "
        "The workforce survey included companies operating in four countries.",
        2025, "Crossref")])
    monkeypatch.setattr(discovery, "arxiv", lambda *_: [])
    return worker


def test_workspace_isolation_and_background_progress(pipeline):
    def account():
        response = client.post("/accounts")
        assert response.status_code == 201
        assert "no-store" in response.headers["cache-control"]
        return {"Authorization": "Bearer " + response.json()["key"]}

    with TestClient(api.create_app()) as client:
        first, second = account(), account()
        assert client.post("/accounts/check", headers=first).json()["private"]
        assert client.get("/research/runs", headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert client.get("/research/runs", headers={"X-Folio-Private": "1"}).status_code == 401
        assert client.post("/research/jobs", headers=first, json={}).status_code == 409
        request = dict(mode="topic", topic="workforce trends", search_scope="papers", max_pages=2)
        assert client.post("/research/deep", headers=first, json=request).status_code == 409
        response = client.post("/research/tasks", headers=first, json=request)
        assert response.status_code == 202
        job = response.json()["job_id"]
        status = "/research/tasks/" + job
        report = "/research/deep/runs/" + job
        for _ in range(200):
            task = client.get(status, headers=first).json()
            if task["status"] not in {"queued", "running"}:
                break
            time.sleep(.025)
        assert task["status"] == "completed" and task["pages"] == 1, task
        assert "payload" not in task
        result = client.get(report, headers=first).json()
        assert result["coverage"]["llm_calls"] == 0
        assert len(result["coverage"]["source_signals"]["S1"]) == 4
        assert client.post("/research/tasks", json=request, headers=first).json() == {"job_id": job, "cached": True}
        reply = client.post("/research/chat", headers=first, json={"question": "Headcount?", "run_id": job}).json()
        assert reply["answerable"] and "12%" in reply["message"], reply
        chat = "/research/chat/" + reply["session_id"]
        assert client.get(chat, headers=first).status_code == 200
        for outsider in ({}, second):
            for url in (status, report, chat):
                assert client.get(url, headers=outsider).status_code == 404
            for url in ("/research/runs", "/research/chats", "/research/deep/runs", "/research/tasks"):
                assert job not in client.get(url, headers=outsider).text
            for payload in ({"session_id": reply["session_id"]}, {"run_id": job}):
                assert client.post("/research/chat", headers=outsider,
                                   json={"question": "test", **payload}).status_code == 404
        assert job in client.get("/research/chats", headers=first).text
        assert job in client.get("/research/runs", headers=first).text
        assert client.post("/research/tasks", json=request, headers=second).json()["job_id"] != job


def test_atomic_coalescing_limits_and_restart(pipeline):
    queue = Workspace(pipeline.documents)
    request = ResearchRequest(topic="test", mode="topic")
    with ThreadPoolExecutor(max_workers=6) as pool:
        jobs = list(pool.map(lambda _: queue.enqueue(request, "a")[0], range(10)))
    assert len(set(jobs)) == 1
    assert queue.active("a")[0]["id"] == jobs[0]
    assert not queue.active("")
    task = Workspace(pipeline.documents).claim()
    assert task["id"] == jobs[0]
    assert queue.enqueue(request, "a", fresh=True) == (jobs[0], False)
    for i in range(11):
        queue.enqueue(request, str(i))
    with pytest.raises(OverflowError):
        queue.enqueue(request, "full")
    assert queue.claim() and not queue.claim()
    with pipeline.documents._connect() as conn:
        conn.execute("UPDATE folio_tasks SET updated=0 WHERE id=?", (task["id"],))
    assert queue.claim()
    assert queue.status(jobs[0], "a")["status"] == "interrupted"


def test_refresh_and_expiry(pipeline):
    queue = Workspace(pipeline.documents)
    req = ResearchRequest(topic="workforce trends", mode="topic", search_scope="papers")
    job, _ = queue.enqueue(req, "")
    queue.execute(pipeline, queue.claim())
    assert queue.enqueue(req, "") == (job, True)
    replacement = queue.enqueue(req, "", fresh=True)[0]
    assert replacement != job
    assert queue.enqueue(req, "", fresh=True) == (replacement, False)
    with pipeline.documents._connect() as conn:
        conn.execute("UPDATE folio_tasks SET updated=0, status='completed'")
    assert not queue.enqueue(req, "")[1]
