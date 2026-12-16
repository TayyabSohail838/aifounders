"""SQLite persistence. A run is one JSON document; that keeps the schema trivial
and lets a run be exported, snapshotted as a demo, or replayed as-is."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .config import settings
from .schemas import Run, RunSummary, now

_lock = threading.Lock()
_conn: sqlite3.Connection | None = None


def _db() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        path: Path = settings.db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        _conn = sqlite3.connect(path, check_same_thread=False)
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute(
            """CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY,
                workspace TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                status TEXT NOT NULL,
                demo INTEGER NOT NULL DEFAULT 0,
                doc TEXT NOT NULL
            )"""
        )
        _conn.execute("CREATE INDEX IF NOT EXISTS runs_ws ON runs(workspace, created_at)")
    return _conn


def save(run: Run) -> Run:
    run.updated_at = now()
    with _lock:
        _db().execute(
            """INSERT INTO runs (id, workspace, created_at, updated_at, status, demo, doc)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,
                 status=excluded.status, doc=excluded.doc""",
            (run.id, run.workspace, run.created_at, run.updated_at, run.status, int(run.demo),
             run.model_dump_json()),
        )
        _db().commit()
    return run


def get(run_id: str) -> Run | None:
    with _lock:
        row = _db().execute("SELECT doc FROM runs WHERE id = ?", (run_id,)).fetchone()
    return Run.model_validate_json(row[0]) if row else None


def list_for(workspace: str, limit: int = 50) -> list[RunSummary]:
    with _lock:
        rows = _db().execute(
            """SELECT doc FROM runs WHERE workspace = ? OR demo = 1
               ORDER BY demo ASC, created_at DESC LIMIT ?""",
            (workspace, limit),
        ).fetchall()
    out = []
    for (doc,) in rows:
        data = json.loads(doc)
        out.append(
            RunSummary(
                id=data["id"],
                title=data["idea"].get("title") or data["idea"]["raw"][:60],
                status=data["status"],
                created_at=data["created_at"],
                verdict=(data.get("verdict") or {}).get("label"),
                decision=(data.get("decision") or {}).get("choice"),
                demo=bool(data.get("demo")),
            )
        )
    return out


def all_runs(workspace: str | None = None) -> list[Run]:
    with _lock:
        if workspace:
            rows = _db().execute("SELECT doc FROM runs WHERE workspace = ?", (workspace,)).fetchall()
        else:
            rows = _db().execute("SELECT doc FROM runs").fetchall()
    return [Run.model_validate_json(r[0]) for r in rows]


def delete(run_id: str) -> None:
    with _lock:
        _db().execute("DELETE FROM runs WHERE id = ? AND demo = 0", (run_id,))
        _db().commit()


def stale_running() -> list[Run]:
    """Runs left mid-stage by a restart: they are marked as failed so the
    founder can press Retry instead of waiting forever."""
    busy = ("framing", "researching", "debating", "simulating", "finalizing")
    with _lock:
        rows = _db().execute(
            f"SELECT doc FROM runs WHERE status IN ({','.join('?' * len(busy))})", busy
        ).fetchall()
    return [Run.model_validate_json(r[0]) for r in rows]
