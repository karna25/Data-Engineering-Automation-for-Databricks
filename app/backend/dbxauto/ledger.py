"""SQLite factual ledger: the single authoritative record of runs, objects, artifacts, jobs, spend and events.

LangGraph checkpoints (later) record workflow position only; they never replace these facts.
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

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
  object_id TEXT, payload_json TEXT, synthetic INTEGER NOT NULL DEFAULT 0, provenance TEXT NOT NULL DEFAULT 'local'
);
CREATE INDEX IF NOT EXISTS events_by_run ON events (run_id, seq);
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, version INTEGER NOT NULL, at TEXT NOT NULL,
  approved_by TEXT NOT NULL, kind TEXT NOT NULL, envelope_json TEXT NOT NULL, fingerprint TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS human_decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, object_id TEXT NOT NULL, at TEXT NOT NULL,
  decision TEXT NOT NULL, by TEXT NOT NULL, notes TEXT, from_state TEXT NOT NULL, to_state TEXT NOT NULL
);
"""

# Agent harness: model budget holds, planning's reported scope, graph threads and job observation history.
SCHEMA += """
CREATE TABLE IF NOT EXISTS budget_reservations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, object_id TEXT, role TEXT, amount TEXT NOT NULL,
  state TEXT NOT NULL, call_id INTEGER, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scope_reports (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, approval_version INTEGER, object_ids TEXT NOT NULL,
  dependencies_changed INTEGER NOT NULL DEFAULT 0, notes TEXT, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS graph_threads (
  thread_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, object_id TEXT, waiting_for TEXT, waiting_ref TEXT,
  last_node TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS job_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id TEXT NOT NULL, observed_at TEXT NOT NULL, state TEXT NOT NULL,
  result_state TEXT, error_excerpt TEXT, observer TEXT NOT NULL
);
"""

# Columns added after the first release; applied to existing local ledgers on open.
MIGRATIONS = [
    ("events", "provenance", "TEXT NOT NULL DEFAULT 'local'"),
    ("qa_evidence", "assertions_json", "TEXT"),
    ("model_calls", "request_id", "TEXT"),
    ("model_calls", "model", "TEXT"),
    ("model_calls", "role", "TEXT"),
    ("model_calls", "object_id", "TEXT"),
    ("model_calls", "reservation", "TEXT"),
    ("model_calls", "stop_reason", "TEXT"),
    ("model_calls", "truncated", "INTEGER NOT NULL DEFAULT 0"),
    ("model_calls", "provenance", "TEXT"),
    ("model_calls", "manifest_id", "TEXT"),
    ("model_calls", "price_version", "TEXT"),
    ("model_calls", "summary", "TEXT"),
    ("jobs", "applied_at", "TEXT"),
]

# Where an event's facts came from: computed locally, the fake workspace, live Databricks, or a labelled test event.
PROVENANCE = {"local", "mock", "live", "test"}


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


class Ledger:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # Concurrency: WAL lets readers run while one writer commits; busy_timeout makes a second writer
        # (another process, such as the job watcher) wait for the lock instead of failing with
        # "database is locked". Every write is a short autocommit statement or a short BEGIN IMMEDIATE block.
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout = 15000")
        self.db.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.db.execute("PRAGMA journal_mode = WAL")
            self.db.execute("PRAGMA synchronous = NORMAL")
        self.db.executescript(SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        for table, column, decl in MIGRATIONS:
            cols = {r["name"] for r in self.db.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")

    # ------------------------------------------------------------------ generic
    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.db.execute(sql, tuple(params))

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        with self._lock:
            row = self.db.execute(sql, tuple(params)).fetchone()
        return dict(row) if row else None

    def all(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            rows = self.db.execute(sql, tuple(params)).fetchall()
        return [dict(r) for r in rows]

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """A short write transaction. BEGIN IMMEDIATE takes the write lock up front, so two writers queue
        (bounded by busy_timeout) rather than deadlock on a lock upgrade. Nested use joins the outer block."""
        with self._lock:
            if self.db.in_transaction:
                yield
                return
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            self.db.execute("COMMIT")

    # ------------------------------------------------------------------ events
    def event(self, run_id: str, kind: str, object_id: str | None = None, payload: dict | None = None,
              synthetic: bool = False, provenance: str | None = None) -> int:
        prov = provenance or ("mock" if synthetic else "local")
        if prov not in PROVENANCE:
            raise ValueError(f"unknown provenance {prov}")
        cur = self.execute(
            "INSERT INTO events (run_id, at, kind, object_id, payload_json, synthetic, provenance) VALUES (?,?,?,?,?,?,?)",
            (run_id, now(), kind, object_id, json.dumps(payload or {}, default=str), int(synthetic or prov in {"mock", "test"}), prov))
        return int(cur.lastrowid)

    def events_since(self, run_id: str, after_seq: int = 0, limit: int | None = None) -> list[dict]:
        sql = "SELECT * FROM events WHERE run_id = ? AND seq > ? ORDER BY seq"
        params: tuple = (run_id, after_seq)
        if limit:
            sql += " LIMIT ?"
            params += (int(limit),)
        rows = self.all(sql, params)
        for r in rows:
            r["payload"] = json.loads(r.pop("payload_json") or "{}")
            r["synthetic"] = bool(r["synthetic"])
        return rows
