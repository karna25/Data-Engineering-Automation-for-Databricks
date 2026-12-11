"""QA input envelope, immutable QA input manifest, and the Development-absence check.

Before every QA generation or QA repair call the harness stores a manifest (every input artifact with its hash)
and the exact rendered request, then checks that no Development artifact, hash or source text is present.
A failed check refuses the call: nothing is sent and no model spend is used.
"""
from __future__ import annotations

import hashlib
import json
import re

from .runs import RunError, RunManager

FORBIDDEN_TYPES = {"development_notebook", "development_prompt", "development_summary", "development_expectation"}
QA_ENVELOPE_TYPES = {"object_contract", "bronze_schema", "target_schema", "source_profile", "kb_page", "clarification",
                     "qa_conventions", "qa_notebook", "repair_context"}
SHINGLE = 4  # consecutive non-trivial source lines


class QaIsolationViolation(RunError):
    def __init__(self, message: str) -> None:
        super().__init__(message, "qa_isolation_violation")


def _norm_lines(source: str) -> list[str]:
    """Non-trivial code lines. Comments, imports and widget reads are boilerplate every notebook shares, so they are
    left out of the comparison; what remains is the logic a QA author could only have copied."""
    out = []
    for ln in source.splitlines():
        t = " ".join(ln.strip().split())
        if len(t) < 12 or t.startswith("#") or t.startswith(("import ", "from ")) or "dbutils.widgets.get" in t:
            continue
        out.append(t)
    return out


def request_text(request: dict) -> str:
    """The text a QA-role request sends that the harness, not the model, chose: the system prompt and every user-role
    message (instructions, envelope and tool results), as plain text with real line breaks."""
    parts: list[str] = [str(request.get("system", ""))]

    def walk(v) -> None:
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    for msg in request.get("messages", []):
        if msg.get("role") == "user":
            walk(msg.get("content"))
    return "\n".join(parts)


def _shingles(source: str) -> set[str]:
    lines = _norm_lines(source)
    return {hashlib.sha256("\n".join(lines[i:i + SHINGLE]).encode()).hexdigest() for i in range(max(0, len(lines) - SHINGLE + 1))}


def development_fingerprints(m: RunManager, run_id: str) -> dict:
    """Everything that identifies Development work in this run: artifact IDs, hashes and source shingles."""
    ids, hashes, shingles, texts = set(), set(), set(), []
    for a in m.store.list(run_id):
        if a["artifact_type"] in FORBIDDEN_TYPES:
            ids.add(a["artifact_id"])
            hashes.add(a["sha256"])
            src = m.store.read(a["artifact_id"]).decode("utf-8", "replace")
            shingles |= _shingles(src)
            texts.append(src)
    return {"ids": ids, "hashes": hashes, "shingles": shingles}


def absence_check(m: RunManager, run_id: str, rendered: str) -> list[str]:
    """Return the reasons the rendered request is contaminated (empty when clean)."""
    fp = development_fingerprints(m, run_id)
    reasons = [f"development artifact id {i}" for i in sorted(fp["ids"]) if i in rendered]
    reasons += [f"development artifact hash {h[:12]}" for h in sorted(fp["hashes"]) if h in rendered or h[:16] in rendered]
    if re.search(r"development_notebook:[A-Za-z0-9_-]+:" + re.escape(run_id), rendered):
        reasons.append("development notebook reference")
    hits = _shingles(rendered) & fp["shingles"]
    if hits:
        reasons.append(f"{len(hits)} passage(s) of Development source")
    return reasons


def record_manifest(m: RunManager, run_id: str, object_id: str, purpose: str, items: list[dict], request: dict) -> dict:
    """Store the rendered request and the manifest, then run the check. Raises QaIsolationViolation on failure."""
    for it in items:
        if it["artifact_type"] in FORBIDDEN_TYPES or it["artifact_type"] not in QA_ENVELOPE_TYPES:
            reasons = [f"forbidden or untyped artifact {it['artifact_id']} ({it['artifact_type']})"]
            break
    else:
        reasons = []
    rendered = json.dumps(request, sort_keys=True, default=str)
    reasons += absence_check(m, run_id, request_text(request))
    req_art = m.store.put(run_id=run_id, object_id=object_id, artifact_type="rendered_request", produced_by="harness",
                          data=rendered.encode("utf-8"), meta={"purpose": purpose})
    manifest = {"run_id": run_id, "object_id": object_id, "purpose": purpose, "items": items,
                "forbidden_types_checked": sorted(FORBIDDEN_TYPES) + ["eval assets", "development source text"],
                "check_result": "refused" if reasons else "passed", "reasons": reasons,
                "rendered_request_id": req_art["artifact_id"], "rendered_request_sha256": req_art["sha256"]}
    art = m.store.put(run_id=run_id, object_id=object_id, artifact_type="qa_input_manifest", produced_by="harness",
                      data=json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8"), meta={"purpose": purpose})
    m.ledger.event(run_id, "qa_input_manifest", object_id, {"manifest_id": art["artifact_id"], "check_result": manifest["check_result"],
                                                           "items": len(items), "reasons": reasons[:5]})
    if reasons:
        raise QaIsolationViolation("QA input check refused the call: " + "; ".join(reasons[:5]))
    return {"manifest_id": art["artifact_id"], **manifest}
