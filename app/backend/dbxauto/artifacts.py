"""Immutable, content-addressed artifact store with typed lineage records in the ledger."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .ledger import Ledger, now

# Types the QA generation role may receive (see the QA input boundary in the knowledge base).
QA_ALLOWED_TYPES = {"object_contract", "bronze_schema", "target_schema", "source_profile", "kb_page", "clarification", "qa_conventions"}
DEVELOPMENT_TYPES = {"development_notebook", "development_prompt", "development_summary", "development_expectation"}
ARTIFACT_TYPES = QA_ALLOWED_TYPES | DEVELOPMENT_TYPES | {
    "qa_notebook", "qa_input_manifest", "rendered_request", "repair_context", "intake_report", "upload", "qa_evidence", "diff", "run_report",
}


class IntegrityError(Exception):
    pass


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ArtifactStore:
    def __init__(self, root: Path, ledger: Ledger) -> None:
        self.root = Path(root)
        self.ledger = ledger
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, *, run_id: str, artifact_type: str, produced_by: str, data: bytes, object_id: str | None = None,
            parent_id: str | None = None, meta: dict | None = None) -> dict:
        if artifact_type not in ARTIFACT_TYPES:
            raise ValueError(f"unknown artifact type {artifact_type}")
        digest = sha256(data)
        path = self.root / digest[:2] / digest
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            path.chmod(0o444)
        n = self.ledger.one("SELECT COUNT(*) AS n FROM artifacts WHERE run_id = ? AND artifact_type = ?", (run_id, artifact_type))["n"]
        artifact_id = f"{artifact_type}:{object_id or 'run'}:{run_id}:r{n + 1}"
        self.ledger.execute(
            "INSERT INTO artifacts (artifact_id, run_id, object_id, artifact_type, produced_by, sha256, path, parent_id, created_at, meta_json)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (artifact_id, run_id, object_id, artifact_type, produced_by, digest, str(path), parent_id, now(), json.dumps(meta or {})))
        return self.get(artifact_id)

    def get(self, artifact_id: str) -> dict:
        row = self.ledger.one("SELECT * FROM artifacts WHERE artifact_id = ?", (artifact_id,))
        if row is None:
            raise KeyError(artifact_id)
        row["meta"] = json.loads(row.pop("meta_json") or "{}")
        return row

    def read(self, artifact_id: str) -> bytes:
        row = self.get(artifact_id)
        data = Path(row["path"]).read_bytes()
        if sha256(data) != row["sha256"]:
            raise IntegrityError(f"{artifact_id} content does not match its recorded hash")
        return data

    def list(self, run_id: str, object_id: str | None = None, artifact_type: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM artifacts WHERE run_id = ?", [run_id]
        if object_id:
            sql, args = sql + " AND object_id = ?", args + [object_id]
        if artifact_type:
            sql, args = sql + " AND artifact_type = ?", args + [artifact_type]
        return self.ledger.all(sql + " ORDER BY created_at", args)
