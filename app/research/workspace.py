"""Accounts, run ownership and a bounded queue sharing the research database."""
import hashlib
import logging
import secrets
import threading
import time
from copy import copy

from app.research.models import ResearchRequest

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS folio_accounts (
    account TEXT PRIMARY KEY, digest TEXT UNIQUE NOT NULL, created BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS folio_tasks (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL, fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
    status TEXT NOT NULL, stage TEXT NOT NULL, pages INTEGER NOT NULL DEFAULT 0,
    created BIGINT NOT NULL, updated BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS folio_active ON folio_tasks(status, created);
CREATE INDEX IF NOT EXISTS folio_lookup ON folio_tasks(owner, fingerprint, updated);
"""
# Only legacy runs and anonymous jobs belong to the public workspace.
SCOPE = """COALESCE((SELECT owner FROM folio_tasks WHERE id = {table}.run_id),
                  CASE WHEN substr({table}.run_id, 1, 3) = 'pv_' THEN NULL ELSE '' END) = ?"""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Workspace:
    def __init__(self, documents):
        self.db = documents
        self.sql = documents._execute

    def create(self):
        key = "folio_" + secrets.token_urlsafe(32)
        with self.db._connect() as conn:
            self.sql(conn, "INSERT INTO folio_accounts(account,digest,created) VALUES (?,?,?)",
                     (secrets.token_hex(16), digest(key), int(time.time())))
        return key

    def authenticate(self, key):
        if not key or len(key) != 49:
            return None
        with self.db._connect() as conn:
            row = self.sql(conn, "SELECT account FROM folio_accounts WHERE digest=?", (digest(key),)).fetchone()
        return row["account"] if row else None

    def owns(self, run_id, owner):
        with self.db._connect() as conn:
            row = self.sql(conn, "SELECT owner FROM folio_tasks WHERE id=?", (run_id,)).fetchone()
        return row["owner"] == owner if row else not owner and not run_id.startswith("pv_")

    def _lock_queue(self, conn):
        # Serialize only admission/claim, never discovery or page downloads.
        if self.db._postgres:
            conn.execute("SELECT pg_advisory_xact_lock(6149207)")
        else:
            conn.execute("BEGIN IMMEDIATE")

    def enqueue(self, request, owner, fresh=False):
        now = int(time.time())
        payload = request.model_dump_json()
        signature = digest(payload)
        with self.db._connect() as conn:
            self._lock_queue(conn)
            previous = self.sql(conn, """
                SELECT id, status FROM folio_tasks WHERE owner=? AND fingerprint=?
                AND (status IN ('queued','running') OR (status='completed' AND updated>=?))
                ORDER BY CASE WHEN status = 'completed' THEN 1 ELSE 0 END, updated DESC LIMIT 1
            """, (owner, signature, now - 300)).fetchone()
            if previous and (not fresh or previous["status"] != "completed"):
                return previous["id"], previous["status"] == "completed"
            active = self.sql(conn, "SELECT COUNT(*) AS n FROM folio_tasks WHERE status IN ('queued','running')").fetchone()
            if active["n"] >= 12:
                raise OverflowError("Queue is full")
            job = ("pv_" if owner else "web_") + secrets.token_hex(16)
            self.sql(conn, """
                INSERT INTO folio_tasks(id,owner,fingerprint,payload,status,stage,created,updated)
                VALUES (?,?,?,?,'queued','queued',?,?)
            """, (job, owner, signature, payload, now, now))
        return job, False

    def status(self, job, owner):
        with self.db._connect() as conn:
            row = self.sql(conn, """SELECT id,status,stage,pages,created,updated FROM folio_tasks
                                   WHERE id=? AND owner=?""", (job, owner)).fetchone()
        return dict(row) if row else None

    def active(self, owner):
        with self.db._connect() as conn:
            rows = self.sql(conn, """SELECT id,status,stage,pages,created FROM folio_tasks
                WHERE owner=? AND status IN ('queued','running') ORDER BY created DESC""", (owner,)).fetchall()
        return [dict(row) for row in rows]

    def claim(self):
        now = int(time.time())
        with self.db._connect() as conn:
            self._lock_queue(conn)
            # Never replay a possibly billed summary after a worker dies.
            expired = self.sql(conn, """SELECT id FROM folio_tasks
                WHERE status='running' AND updated<?""", (now - 900,)).fetchall()
            for row in expired:
                current = self.sql(conn, "SELECT status FROM research_runs WHERE run_id=?", (row["id"],)).fetchone()
                # A crash can occur after saving the final report, before acknowledging it.
                state = current["status"] if current and current["status"] in ("completed", "partial") else "interrupted"
                changed = self.sql(conn, """UPDATE folio_tasks SET status=?,stage=?,payload='', updated=?
                    WHERE id=? AND status='running' AND updated<?""", (state, state, now, row["id"], now - 900))
                if changed.rowcount:
                    self.sql(conn, """UPDATE research_runs SET status='failed', error='Worker interrupted'
                        WHERE run_id=? AND status='running'""", (row["id"],))
            count = self.sql(conn, "SELECT COUNT(*) AS n FROM folio_tasks WHERE status='running'").fetchone()
            if count["n"] >= 2:
                return None
            row = self.sql(conn, """SELECT id,owner,payload FROM folio_tasks
                                  WHERE status='queued' ORDER BY created,id LIMIT 1""").fetchone()
            if not row:
                return None
            self.sql(conn, """UPDATE folio_tasks SET status='running', stage='planning', updated=?
                              WHERE id=?""", (now, row["id"]))
            return dict(row)

    def execute(self, pipeline, task):
        job = task["id"]

        def progress(event):
            stage = event.get("event")
            if stage not in {"run_started", "crawl_started", "page_processed", "refining", "synthesizing"}:
                return
            with self.db._connect() as conn:
                self.sql(conn, """UPDATE folio_tasks SET stage=?,pages=COALESCE(?,pages),updated=?
                    WHERE id=? AND status='running'""", (stage, event.get("pages"), int(time.time()), job))

        status = "failed"
        try:
            worker = copy(pipeline)
            worker.progress_callback = progress
            request = ResearchRequest.model_validate_json(task["payload"])
            result = worker.run(request, run_id=job)
            status = result.status.value
        except Exception:
            log.exception("Background research failed for %s", job)
            self.db.update_run(job, status="failed", error="Research worker failed")
        finally:
            with self.db._connect() as conn:
                self.sql(conn, """UPDATE folio_tasks SET status=?, stage=?, updated=?, payload=''
                    WHERE id=? AND status='running'""", (status, status, int(time.time()), job))


class ResearchWorkers:
    def __init__(self, pipeline_factory):
        self.factory = pipeline_factory
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.threads = []

    def start(self):
        self.stop.clear()
        for _ in range(2):
            thread = threading.Thread(target=self.loop, daemon=True, name="folio-research")
            self.threads.append(thread)
            thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
        for thread in self.threads:
            thread.join(timeout=1)
        self.threads.clear()

    def loop(self):
        while not self.stop.is_set():
            self.wake.clear()
            try:
                pipeline = self.factory()
                queue = Workspace(pipeline.documents)
                task = queue.claim()
                if task:
                    queue.execute(pipeline, task)
                    continue
            except Exception:
                log.exception("Research queue unavailable")
            self.wake.wait(12)
