---
id: quality-and-testing.qa-outcome-classification
title: QA outcome classification — qa_error versus qa_failed
category: quality-and-testing
audience: [qa, repair-qa, backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§10C", "§10D", "§10E", "§11", "§15 T7", "§15 T12", "§15 T18"]
tags: [qa_error, qa_failed, qa_passed, classification, repair-eligibility]
qa_retrievable: true
---

# QA outcome classification — `qa_error` versus `qa_failed`

## Purpose and applicability

Decides what a QA run's result means for the object and whether any repair is allowed. Used by the backend run manager, QA repair, Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §10E):*
- **`qa_failed`**: the QA notebook ran correctly and **an assertion reported a real failure**. Preserved; **never** auto-repaired; may go to `awaiting_human_decision` with an optional diagnosis.
- **`qa_error`**: a QA notebook **technical exception**, or **missing/invalid evidence** (missing, unparseable or hash-mismatched file). Eligible for targeted QA-notebook repair within the repair bound (`qa_error → qa_repairing → scanning → qa_running`).
- **`qa_passed`**: evidence verified, every non-skipped assertion passed.

## Decision rules

| Observation | Object outcome | Repair? |
| --- | --- | --- |
| Job succeeded, evidence verified, any assertion `fail` | `qa_failed` | No. Human decision |
| Job succeeded, evidence verified, all non-skipped `pass` | `qa_passed` | — |
| Job failed with a Python/Spark exception in QA code | `qa_error` | Yes, QA notebook only, within bound |
| Job succeeded but evidence missing/unparseable/hash mismatch | `qa_error` | Yes, QA notebook only, within bound |
| Job failed for permission/compute/infrastructure reasons | infrastructure class, not `qa_error` repair | No AI repair; bounded infra retry or `blocked` |
| Assertions `error` inside a verified evidence file | *open* — see OQ-10; this KB treats it as `qa_error` until design review | QA notebook only, within bound |

1. Never convert `qa_failed` to `qa_passed` by changing expectations ([sealing and immutability](../qa-independence/sealing-and-assertion-immutability.md)).
2. A QA repair must not change assertion meaning or expected values; it fixes code only.
3. `skipped` assertions alone do not fail the object, but they are listed for human review and cannot make an object `qa_passed` if **every** assertion was skipped.

## Synthetic examples

*Example (illustrative).* QA raises `AnalysisException: column weight_kgs not found` (typo in QA code). → `qa_error`, QA repair fixes the column name, rescans, reruns.

*Non-happy path.* QA code is fine, but the curated table really has 2 duplicate keys. → `qa_failed`. A proposal to relax the uniqueness assertion is refused; a proposal to change Development to remove duplicates needs recorded human approval.

## Edge cases, failure conditions and escalation

- Repair bound exhausted while `qa_error`: object terminal at `qa_error` (see OQ-01 on terminal versus transient naming).
- QA job timed out: counts as a job submission; classify by evidence (no evidence → `qa_error` if code-caused, infrastructure if platform-caused). Distinguishing the two from Databricks state is open question OQ-11.

## Provenance

IDEA v4.1 §10C (missing/invalid evidence → `qa_error`), §10D (failure classes), §10E (state definitions), §11, §15 T7, T12, T18.

## Related pages

- [Failure classes](../agent-policies/failure-classes.md)
- [Object states](../agent-policies/object-states.md)
- [Repair policy](../agent-policies/repair-policy.md)
