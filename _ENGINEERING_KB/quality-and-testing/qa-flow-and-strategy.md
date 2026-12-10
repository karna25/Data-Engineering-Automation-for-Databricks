---
id: quality-and-testing.qa-flow-and-strategy
title: QA strategy and the v4.1 QA execution flow
category: quality-and-testing
audience: [qa, repair-qa, backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§9", "§10C", "§10E", "§11", "C1", "C4", "C9"]
tags: [qa, flow, temp-views, read-only, evidence, exit-value, hash, per-object]
qa_retrievable: true
---

# QA strategy and the v4.1 QA execution flow

## Purpose and applicability

The single reference for how a per-object QA notebook is designed and executed. Used by the QA generation role, QA repair, the backend that verifies evidence, Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §10C, §11, C1, C4):* one QA notebook per curated object, designed independently from the approved contract and Bronze/target schemas. It reads the **real** Bronze and curated tables, using **session temp views only**, and reports through an exit-value summary plus an evidence file in the run's evidence volume. **No persistent test tables, no target-notebook invocation, no cleanup writes.**

## The flow (as IDEA v4.1 defines it)

1. **Sealed QA revision.** The QA artifact is generated from the stored [QA input manifest](../qa-independence/qa-input-manifest.md), sealed as an immutable revision with a content hash, scanned and imported.
2. **Prerequisite.** QA never runs before the object is `dev_succeeded` (§10E).
3. **Read real data.** Under the read-only QA principal, read the run's Bronze and curated tables; build session temp views for typed/filtered source-grain checks.
4. **Compute assertions.** Each assertion compares an expected value **derived independently from the DOMD contract and Bronze** with the observed value in curated output (or a source-grain condition on Bronze).
5. **Write evidence.** Write the evidence JSON to the run's evidence volume ([format](qa-evidence-format.md)).
6. **Return the exit-value summary.** Small JSON with counts, verdict, evidence path and SHA-256.
7. **Backend verification.** The backend, as the orchestrator principal, reads the file, checks the hash against the summary, and records it in SQLite.
8. **Status per assertion:** `pass | fail | error | skipped`; object outcome per [QA outcome classification](qa-outcome-classification.md).

## Decision rules

1. Cover, per object: grain/key, completeness, join cardinality, value rules, source-grain rules, reconciliation, nulls/duplicates, negative and boundary conditions, audit traceability.
2. Every `grain: source` rule in the contract has at least one source-grain assertion.
3. Use observed data; never emit a static "QA passed" string.
4. An assertion that cannot be evaluated (missing column) is `error` or `skipped` with a reason, never `pass`.
5. QA does not modify any table. Temp views only.

## Synthetic examples

*Example (illustrative).* Fictional object "one row per `shipment_id`": QA builds a temp view of non-void Bronze shipments, computes distinct keys (expected), counts curated rows and distinct curated keys (observed), checks they match, then checks each documented derivation on a joined temp view of Bronze and curated by key.

*Non-happy path.* The QA notebook tries `CREATE TABLE qa_tmp AS ...`. The static gate rejects it (DDL outside the QA write allowlist); even if missed, the QA principal lacks the privilege and the job fails as a QA code/permission error, not a pass.

## Edge cases, failure conditions and escalation

- Curated table missing although Development reported success: QA `error`; the run manager should not have started QA without a verified Development result.
- Evidence written but exit value missing (notebook crashed after write): `qa_error`.
- Very large offending sets: bounded sample in evidence; counts are exact.

## Provenance

IDEA v4.1 §4A item 4, §9 (QA role), §10C, §10E, §11, changes C1, C4, C9.

## Related pages

- [QA design input boundary](../qa-independence/qa-design-input-boundary.md)
- [QA evidence format](qa-evidence-format.md)
- [QA outcome classification](qa-outcome-classification.md)
