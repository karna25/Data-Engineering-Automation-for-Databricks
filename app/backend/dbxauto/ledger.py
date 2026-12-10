"""SQLite factual ledger: the single authoritative record of runs, objects, artifacts, jobs, spend and events.

LangGraph checkpoints (later) record workflow position only; they never replace these facts.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, instruction TEXT, status TEXT NOT NULL,
  scope TEXT, n_objects TEXT, intake_json TEXT, approval_json TEXT, stop_reason TEXT
);
CREATE TABLE IF NOT EXISTS run_transitions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, at TEXT NOT NULL,
  from_status TEXT, to_status TEXT NOT NULL, reason TEXT
);
CREATE TABLE IF NOT EXISTS objects (
  run_id TEXT NOT NULL, object_id TEXT NOT NULL, name TEXT, state TEXT NOT NULL,
  is_terminal INTEGER NOT NULL DEFAULT 0, dev_repairs_used INTEGER NOT NULL DEFAULT 0,
  qa_repairs_used INTEGER NOT NULL DEFAULT 0, scan_repairs_used INTEGER NOT NULL DEFAULT 0,
  stale INTEGER NOT NULL DEFAULT 0, signoff TEXT NOT NULL DEFAULT 'pending',
  signoff_by TEXT, signoff_at TEXT, signoff_notes TEXT, reason TEXT,
  PRIMARY KEY (run_id, object_id)
);
CREATE TABLE IF NOT EXISTS object_transitions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, object_id TEXT NOT NULL, at TEXT NOT NULL,
  from_state TEXT, to_state TEXT NOT NULL, reason TEXT, refs_json TEXT
);
CREATE TABLE IF NOT EXISTS artifacts (
  artifact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, object_id TEXT, artifact_type TEXT NOT NULL,
  produced_by TEXT NOT NULL, sha256 TEXT NOT NULL, path TEXT NOT NULL, parent_id TEXT,
  created_at TEXT NOT NULL, meta_json TEXT
);
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT, artifact_id TEXT NOT NULL, at TEXT NOT NULL,
  verdict TEXT NOT NULL, findings_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
  submission_id TEXT PRIMARY KEY, idempotency_key TEXT UNIQUE NOT NULL, run_id TEXT NOT NULL,
  object_id TEXT, kind TEXT NOT NULL, artifact_id TEXT, run_as TEXT NOT NULL,
  databricks_run_id TEXT, state TEXT NOT NULL, result_state TEXT, submitted_at TEXT NOT NULL,
  finished_at TEXT, exit_value TEXT, error TEXT, failure_class TEXT, attempt INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS ingestions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, attempt INTEGER NOT NULL, at TEXT NOT NULL,
  status TEXT NOT NULL, detail_json TEXT
);
CREATE TABLE IF NOT EXISTS model_calls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, at TEXT NOT NULL, purpose TEXT,
  input_tokens INTEGER, output_tokens INTEGER, cache_read_tokens INTEGER, cache_write_tokens INTEGER,
  estimated_cost TEXT NOT NULL, worst_case_cost TEXT, max_output_tokens INTEGER
);
CREATE TABLE IF NOT EXISTS qa_evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, object_id TEXT NOT NULL, submission_id TEXT,
  qa_revision_sha TEXT, evidence_path TEXT, claimed_sha256 TEXT, actual_sha256 TEXT,
  verdict TEXT, outcome TEXT NOT NULL, reason TEXT, summary_json TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL,
  object_id TEXT, payload_json TEXT, synthetic INTEGER NOT NULL DEFAULT 0
);
"""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


class Ledger:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.db.execute("PRAGMA journal_mode = WAL")
        self.db.executescript(SCHEMA)

    # ------------------------------------------------------------------ generic
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.db.execute(sql, tuple(params))

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        row = self.execute(sql, params).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        return [dict(r) for r in self.execute(sql, params).fetchall()]

    # ------------------------------------------------------------------ events
    def event(self, run_id: str, kind: str, object_id: str | None = None, payload: dict | None = None,
              synthetic: bool = False) -> int:
        cur = self.execute(
            "INSERT INTO events (run_id, at, kind, object_id, payload_json, synthetic) VALUES (?,?,?,?,?,?)",
            (run_id, now(), kind, object_id, json.dumps(payload or {}, default=str), int(synthetic)))
        return int(cur.lastrowid)

    def events_since(self, run_id: str, after_seq: int = 0) -> list[dict]:
        rows = self.all("SELECT * FROM events WHERE run_id = ? AND seq > ? ORDER BY seq", (run_id, after_seq))
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
            r["synthetic"] = bool(r["synthetic"])
        return rows
