"""Persistence. A run is one JSON document; that keeps the schema trivial and
lets a run be exported, snapshotted as a demo, or replayed as-is.

Two backends with the same functions:
  * SQLite (default): one file, for local use and a single-server deploy.
  * Supabase Postgres (when SUPABASE_URL is set): for serverless hosts such as
    Vercel, where every request may land on a fresh machine.

A short "lease" column lets exactly one request work on a run at a time.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

import httpx

from .config import settings
from .schemas import Run, RunSummary, now

BUSY = ("framing", "researching", "debating", "simulating", "finalizing")


def _summary(data: dict) -> RunSummary:
    return RunSummary(
        id=data["id"],
        title=data.get("title") or (data.get("raw") or "")[:60],
        status=data["status"],
        created_at=data["created_at"],
        verdict=data.get("verdict"),
        decision=data.get("decision"),
        demo=bool(data.get("demo")),
    )


# ───────────────────────────── SQLite ─────────────────────────────

class _SQLite:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    def db(self) -> sqlite3.Connection:
        if self._conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute(
                """CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    workspace TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    status TEXT NOT NULL,
                    demo INTEGER NOT NULL DEFAULT 0,
                    doc TEXT NOT NULL,
                    lease_until REAL
                )"""
            )
            cols = {row[1] for row in conn.execute("PRAGMA table_info(runs)")}
            if "lease_until" not in cols:  # databases created before leases existed
                conn.execute("ALTER TABLE runs ADD COLUMN lease_until REAL")
            conn.execute("CREATE INDEX IF NOT EXISTS runs_ws ON runs(workspace, created_at)")
            self._conn = conn
        return self._conn

    def save(self, run: Run) -> None:
        with self.lock:
            self.db().execute(
                """INSERT INTO runs (id, workspace, created_at, updated_at, status, demo, doc)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,
                     status=excluded.status, doc=excluded.doc""",
                (run.id, run.workspace, run.created_at, run.updated_at, run.status, int(run.demo),
                 run.model_dump_json()),
            )
            self.db().commit()

    def get(self, run_id: str) -> Run | None:
        with self.lock:
            row = self.db().execute("SELECT doc FROM runs WHERE id = ?", (run_id,)).fetchone()
        return Run.model_validate_json(row[0]) if row else None

    def list_for(self, workspace: str, limit: int) -> list[RunSummary]:
        with self.lock:
            rows = self.db().execute(
                """SELECT doc FROM runs WHERE workspace = ? OR demo = 1
                   ORDER BY demo ASC, created_at DESC LIMIT ?""",
                (workspace, limit),
            ).fetchall()
        out = []
        for (doc,) in rows:
            d = json.loads(doc)
            out.append(_summary({
                "id": d["id"], "status": d["status"], "created_at": d["created_at"], "demo": d.get("demo"),
                "title": d["idea"].get("title"), "raw": d["idea"]["raw"],
                "verdict": (d.get("verdict") or {}).get("label"),
                "decision": (d.get("decision") or {}).get("choice"),
            }))
        return out

    def all_runs(self, workspace: str | None) -> list[Run]:
        with self.lock:
            if workspace:
                rows = self.db().execute("SELECT doc FROM runs WHERE workspace = ?", (workspace,)).fetchall()
            else:
                rows = self.db().execute("SELECT doc FROM runs").fetchall()
        return [Run.model_validate_json(r[0]) for r in rows]

    def delete(self, run_id: str) -> None:
        with self.lock:
            self.db().execute("DELETE FROM runs WHERE id = ? AND demo = 0", (run_id,))
            self.db().commit()

    def stale_running(self) -> list[Run]:
        with self.lock:
            rows = self.db().execute(
                f"SELECT doc FROM runs WHERE status IN ({','.join('?' * len(BUSY))})", BUSY
            ).fetchall()
        return [Run.model_validate_json(r[0]) for r in rows]

    def claim(self, run_id: str, seconds: float) -> bool:
        t = time.time()
        with self.lock:
            cur = self.db().execute(
                "UPDATE runs SET lease_until = ? WHERE id = ? AND (lease_until IS NULL OR lease_until < ?)",
                (t + seconds, run_id, t),
            )
            self.db().commit()
        return cur.rowcount == 1

    def release(self, run_id: str) -> None:
        with self.lock:
            self.db().execute("UPDATE runs SET lease_until = NULL WHERE id = ?", (run_id,))
            self.db().commit()

    def leased(self, run_id: str) -> bool:
        with self.lock:
            row = self.db().execute("SELECT lease_until FROM runs WHERE id = ?", (run_id,)).fetchone()
        return bool(row and row[0] and row[0] > time.time())


# ───────────────────────────── Supabase ─────────────────────────────

class _Supabase:
    """Talks to Supabase's REST API (PostgREST) directly: no extra SDK needed.
    Use the project's secret / service_role key; row level security stays on with
    no policies, so the public anon key can't read anything."""

    def __init__(self, url: str, key: str):
        self.base = url.rstrip("/") + "/rest/v1/runs"
        headers = {"apikey": key, "Content-Type": "application/json"}
        if key.startswith("eyJ"):  # legacy JWT keys also go in Authorization
            headers["Authorization"] = f"Bearer {key}"
        self.http = httpx.Client(headers=headers, timeout=15)

    def _req(self, method: str, params: dict | None = None, body=None, prefer: str = "") -> list[dict]:
        headers = {"Prefer": prefer} if prefer else {}
        for attempt in range(3):
            try:
                r = self.http.request(method, self.base, params=params, json=body, headers=headers)
            except httpx.TransportError:
                if attempt == 2:
                    raise
                time.sleep(0.4 * (attempt + 1))
                continue
            if r.status_code >= 500 and attempt < 2:
                time.sleep(0.4 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"Supabase {r.status_code}: {r.text[:200]}")
            return r.json() if r.content else []
        return []

    def save(self, run: Run) -> None:
        self._req("POST", {"on_conflict": "id"}, {
            "id": run.id, "workspace": run.workspace, "created_at": run.created_at,
            "updated_at": run.updated_at, "status": run.status, "demo": run.demo,
            "doc": run.model_dump(mode="json"),
        }, prefer="resolution=merge-duplicates,return=minimal")

    def get(self, run_id: str) -> Run | None:
        rows = self._req("GET", {"id": f"eq.{run_id}", "select": "doc"})
        return Run.model_validate(rows[0]["doc"]) if rows else None

    def list_for(self, workspace: str, limit: int) -> list[RunSummary]:
        rows = self._req("GET", {
            "select": "id,status,created_at,demo,title:doc->idea->>title,raw:doc->idea->>raw,"
                      "verdict:doc->verdict->>label,decision:doc->decision->>choice",
            "or": f"(workspace.eq.{workspace},demo.is.true)",
            "order": "demo.asc,created_at.desc",
            "limit": str(limit),
        })
        return [_summary(r) for r in rows]

    def all_runs(self, workspace: str | None) -> list[Run]:
        params = {"select": "doc"}
        if workspace:
            params["workspace"] = f"eq.{workspace}"
        return [Run.model_validate(r["doc"]) for r in self._req("GET", params)]

    def delete(self, run_id: str) -> None:
        self._req("DELETE", {"id": f"eq.{run_id}", "demo": "is.false"})

    def stale_running(self) -> list[Run]:
        rows = self._req("GET", {"select": "doc", "status": f"in.({','.join(BUSY)})"})
        return [Run.model_validate(r["doc"]) for r in rows]

    def claim(self, run_id: str, seconds: float) -> bool:
        t = time.time()
        rows = self._req("PATCH", {"id": f"eq.{run_id}", "or": f"(lease_until.is.null,lease_until.lt.{t})",
                                   "select": "id"},
                         {"lease_until": t + seconds}, prefer="return=representation")
        return len(rows) == 1

    def release(self, run_id: str) -> None:
        self._req("PATCH", {"id": f"eq.{run_id}"}, {"lease_until": None}, prefer="return=minimal")

    def leased(self, run_id: str) -> bool:
        rows = self._req("GET", {"id": f"eq.{run_id}", "select": "lease_until"})
        return bool(rows and rows[0].get("lease_until") and rows[0]["lease_until"] > time.time())


_backend: _SQLite | _Supabase = (
    _Supabase(settings.supabase_url, settings.supabase_key)
    if settings.supabase_url and settings.supabase_key
    else _SQLite(settings.db_path)
)
KIND = "supabase" if isinstance(_backend, _Supabase) else "sqlite"


# ───────────────────────────── public API ─────────────────────────────

def save(run: Run) -> Run:
    run.updated_at = now()
    _backend.save(run)
    return run


def get(run_id: str) -> Run | None:
    return _backend.get(run_id)


def list_for(workspace: str, limit: int = 50) -> list[RunSummary]:
    """The workspace's own runs plus the read-only sample."""
    return _backend.list_for(workspace, limit)


def all_runs(workspace: str | None = None) -> list[Run]:
    return _backend.all_runs(workspace)


def delete(run_id: str) -> None:
    _backend.delete(run_id)


def stale_running() -> list[Run]:
    """Runs left mid-stage by a restart (single-server mode only)."""
    return _backend.stale_running()


def claim(run_id: str, seconds: float) -> bool:
    """Take the run's work lease. False if another request holds it."""
    return _backend.claim(run_id, seconds)


def release(run_id: str) -> None:
    _backend.release(run_id)


def leased(run_id: str) -> bool:
    return _backend.leased(run_id)
