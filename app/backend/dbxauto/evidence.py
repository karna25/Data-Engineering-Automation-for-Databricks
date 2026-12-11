"""QA evidence channel: validate the exit-value summary, read the evidence file, verify its hash, classify."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from .config import Settings
from .databricks.client import DatabricksClient
from .ids import run_schemas
from .ledger import Ledger, now
from .provisioning import volume_path

SUMMARY_KEYS = {"schema_version", "run_id", "object_id", "qa_revision_hash", "counts", "verdict", "evidence_path", "evidence_sha256"}
STATUSES = {"pass", "fail", "error", "skipped"}
MAX_SUMMARY_BYTES = 4096  # well under the platform exit-value limit (exact limit UNVERIFIED)


@dataclass
class EvidenceOutcome:
    outcome: str  # qa_passed | qa_failed | qa_error
    reason: str
    summary: dict | None = None
    evidence: dict | None = None


def expected_evidence_path(settings: Settings, run_id: str, object_id: str, qa_revision_sha: str) -> str:
    return volume_path(run_schemas(settings.catalog, run_id)["evidence_volume"], object_id, f"{qa_revision_sha}.json")


def verdict_of(assertions: list[dict]) -> str:
    """Provisional precedence (open question OQ-10): fail > error > pass; all-skipped is an error."""
    statuses = [a.get("status") for a in assertions]
    if "fail" in statuses:
        return "fail"
    if "error" in statuses:
        return "error"
    if not any(s == "pass" for s in statuses):
        return "error"
    return "pass"


def evaluate(settings: Settings, client: DatabricksClient, ledger: Ledger, *, run_id: str, object_id: str,
             qa_revision_sha: str, exit_value: str | None, submission_id: str | None = None) -> EvidenceOutcome:
    out = _evaluate(settings, client, run_id, object_id, qa_revision_sha, exit_value)
    s = out.summary or {}
    ledger.execute(
        "INSERT INTO qa_evidence (run_id, object_id, submission_id, qa_revision_sha, evidence_path, claimed_sha256, actual_sha256, verdict, outcome, reason, summary_json, at, assertions_json)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, object_id, submission_id, qa_revision_sha, s.get("evidence_path"), s.get("evidence_sha256"),
         (out.evidence or {}).get("_actual_sha256"), s.get("verdict"), out.outcome, out.reason, json.dumps(out.summary), now(),
         json.dumps((out.evidence or {}).get("assertions")) if out.evidence and "assertions" in out.evidence else None))
    return out


def _evaluate(settings, client, run_id, object_id, qa_sha, exit_value) -> EvidenceOutcome:
    if not exit_value:
        return EvidenceOutcome("qa_error", "QA notebook returned no exit-value summary")
    if len(exit_value.encode()) > MAX_SUMMARY_BYTES:
        return EvidenceOutcome("qa_error", "exit-value summary exceeds the size bound")
    try:
        summary = json.loads(exit_value)
    except json.JSONDecodeError:
        return EvidenceOutcome("qa_error", "exit-value summary is not valid JSON")
    if not isinstance(summary, dict) or not SUMMARY_KEYS <= set(summary):
        return EvidenceOutcome("qa_error", "exit-value summary is missing required fields", summary if isinstance(summary, dict) else None)
    if (summary["run_id"], summary["object_id"], summary["qa_revision_hash"]) != (run_id, object_id, qa_sha):
        return EvidenceOutcome("qa_error", "summary identifies a different run, object or QA revision", summary)
    path = expected_evidence_path(settings, run_id, object_id, qa_sha)
    if summary["evidence_path"] != path:
        return EvidenceOutcome("qa_error", "evidence path is not the run's expected evidence location", summary)
    try:
        data = client.read_file(path, as_principal=settings.orchestrator_id)
    except FileNotFoundError:
        return EvidenceOutcome("qa_error", "evidence file is missing", summary)
    actual = hashlib.sha256(data).hexdigest()
    if actual != summary["evidence_sha256"]:
        return EvidenceOutcome("qa_error", "evidence file hash does not match the summary", summary, {"_actual_sha256": actual})
    try:
        evidence = json.loads(data)
        assertions = evidence["assertions"]
        assert isinstance(assertions, list) and assertions
        for a in assertions:
            assert {"assertion_id", "description", "rule_ref", "expected", "observed", "status"} <= set(a)
            assert a["status"] in STATUSES
    except (ValueError, KeyError, AssertionError, TypeError):
        return EvidenceOutcome("qa_error", "evidence file is unparseable or malformed", summary, {"_actual_sha256": actual})
    evidence["_actual_sha256"] = actual
    v = verdict_of(assertions)
    if v != summary["verdict"]:
        return EvidenceOutcome("qa_error", "summary verdict disagrees with the evidence file", summary, evidence)
    if v == "pass":
        return EvidenceOutcome("qa_passed", "all non-skipped assertions passed", summary, evidence)
    if v == "fail":
        return EvidenceOutcome("qa_failed", "at least one assertion reported a real failure", summary, evidence)
    return EvidenceOutcome("qa_error", "assertions could not be evaluated", summary, evidence)
