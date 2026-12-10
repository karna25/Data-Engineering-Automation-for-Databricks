---
id: quality-and-testing.qa-evidence-format
title: QA evidence format (proposal for design review)
category: quality-and-testing
audience: [qa, repair-qa, backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§10C", "§11", "§15 T18", "§17", "C4"]
tags: [evidence, json, exit-value, sha256, evidence-volume, assertion, summary]
qa_retrievable: true
---

# QA evidence format (proposal for design review)

## Purpose and applicability

Defines the two-part QA evidence channel and a **proposed** JSON shape. Used by QA generation (to emit it), the backend (to verify and record it), Reporting and reviewers. The final schema and size bounds are an IDEA §17 design-review item.

## Definitions and authority

*Policy (IDEA §10C, C4):*
1. **Exit-value summary**: a small, schema-validated JSON in the notebook exit value: run ID, object ID, QA revision hash, assertion counts by status, overall verdict, and the path and SHA-256 of the evidence file. Kept well under the Databricks exit-value size limit (exact limit `UNVERIFIED — confirm during design review`).
2. **Detailed evidence file**: JSON (optional HTML rendering) at the logical location `poc_dev.run_<run_id>_evidence / qa_evidence / <object_id> / <qa_revision_hash>.json`, listing every assertion. The physical Unity Catalog volume path syntax is `UNVERIFIED — confirm during design review`.
3. The backend reads the file as the orchestrator principal, checks its hash against the summary and records it in SQLite. **Missing, unparseable or hash-mismatched evidence → `qa_error`, never `qa_passed`.**

## Proposed shapes *(proposal; finalize at design review)*

Exit-value summary:

```json
{
  "schema_version": "0.1-proposal",
  "run_id": "r7k2",
  "object_id": "O99",
  "qa_revision_hash": "sha256:3f1c…",
  "counts": {"pass": 11, "fail": 1, "error": 0, "skipped": 1},
  "verdict": "fail",
  "evidence_path": "<evidence volume>/qa_evidence/O99/3f1c….json",
  "evidence_sha256": "9ab0…"
}
```

Evidence file (one assertion shown):

```json
{
  "schema_version": "0.1-proposal",
  "run_id": "r7k2", "object_id": "O99", "qa_revision_hash": "sha256:3f1c…",
  "started_at": "2026-01-01T10:00:00Z", "finished_at": "2026-01-01T10:03:12Z",
  "assertions": [
    {
      "assertion_id": "O99-A05",
      "description": "Each delivery line charged <= quoted (source grain)",
      "rule_ref": "O99-R05",
      "grain": "source",
      "expected": "0 violating lines",
      "observed": "2 violating lines",
      "status": "fail",
      "offending_keys_sample": [["D-0007", 3], ["D-0112", 1]],
      "offending_count": 2,
      "sample_limit": 20
    }
  ],
  "summary": {"pass": 11, "fail": 1, "error": 0, "skipped": 1, "verdict": "fail"}
}
```

## Decision rules

1. *(Proposal.)* `verdict` = `fail` if any assertion is `fail`; otherwise `error` if any assertion is `error`; `pass` only if every non-skipped assertion passed and at least one assertion ran. Whether `error` should outrank `fail` is open question OQ-10.
2. Offending-key samples are bounded (proposed default 20) and contain keys only, never full rows, so evidence stays small and safe for screenshots.
3. The evidence file is written once per QA revision run; a rerun of the same revision writes a new file name or overwrites only its own path (decide at design review; hash recorded either way).
4. Secrets, tokens and connection strings never appear in evidence.

## Synthetic example of a non-happy path

The summary says `evidence_sha256 = 9ab0…` but the file the backend reads hashes to `77de…`. Backend records `qa_error` ("evidence hash mismatch"), keeps both values, and does not use the file's verdict (T18).

## Edge cases, failure conditions and escalation

- Summary larger than the size bound: QA code defect → `qa_error`.
- Evidence file present, exit value absent: `qa_error`.
- `skipped` assertions are listed with reasons and surface to human review; they never count as pass.

## Provenance

IDEA v4.1 §10C (evidence channel), §11, §15 T18, §17 (QA evidence JSON schema is a design-review item), change C4. JSON shapes are a proposal.

## Related pages

- [QA flow and strategy](qa-flow-and-strategy.md)
- [QA outcome classification](qa-outcome-classification.md)
- [Per-run schema layout and retention](../databricks-operations/per-run-schema-layout-and-retention.md)
