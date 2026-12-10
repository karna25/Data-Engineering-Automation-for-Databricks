---
id: agent-policies.run-states-and-roll-up
title: Run states and the ordered run-status roll-up
category: agent-policies
audience: [backend-orchestrator, reporting, human-reviewer, planning]
authority: IDEA v4.1 policy
idea_sections: ["§10E", "§10F", "§15 T7", "§15 T8", "§16", "C5"]
tags: [run-state, roll-up, success, partial_success, failed, blocked, cancelled, budget_exhausted]
qa_retrievable: false
---

# Run states and the ordered run-status roll-up

## Purpose and applicability

How a run's status is derived from its objects. For the backend, Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §10E, C5):*
- **Non-terminal run states:** `created`, `intake_complete`, `awaiting_approval`, `running`, `awaiting_clarification`, `awaiting_human_decision`, `cancellation_pending`.
- **Terminal run states:** `success`, `partial_success`, `failed`, `blocked`, `cancelled`, `budget_exhausted` (any approved model, job-count or elapsed-time cap).

**Roll-up, applied in this order once no object can make further progress:**

1. Cancellation requested **and confirmed** → `cancelled` (stays `cancellation_pending` until Databricks confirms).
2. An approved cap stopped work before every object reached a terminal QA result → `budget_exhausted`.
3. Every in-scope object `qa_passed` → `success`.
4. At least one `qa_passed` and at least one not → `partial_success`.
5. No `qa_passed` and at least one `blocked` for a permission, prerequisite, scope or clarification reason → `blocked`.
6. Otherwise → `failed`.

The final report always shows the per-object breakdown, so a `failed` run caused by correctly preserved assertion failures (T7) is clearly different from one caused by technical errors. **Human signoff is a separate dimension** ([human signoff](human-signoff.md)).

## Decision rules

1. Evaluate rules strictly in order; the first match wins.
2. Apply roll-up only when no object can progress; while objects await clarification or a human decision, the run shows the matching non-terminal waiting state.
3. `success` requires technical acceptance to have truly completed; it never implies business acceptance.

## Synthetic examples

| O-a | O-b | Run status |
| --- | --- | --- |
| `qa_passed` | `qa_passed` | `success` |
| `qa_passed` | `qa_failed` | `partial_success` |
| `qa_failed` | `blocked` (missing grant) | `blocked` |
| `qa_failed` | `dev_failed` (bound used) | `failed` |
| `qa_passed` | stopped by 90-min cap | `budget_exhausted` (rule 2 precedes rule 4) |

*Non-happy path.* User cancels; one cancel is unconfirmed. Run stays `cancellation_pending`, not `cancelled`, even though the other object is `qa_passed`.

## Edge cases, failure conditions and escalation

- No timeout exists for `cancellation_pending` (OQ-02).
- Whether an object in `awaiting_human_decision` counts as "can make further progress" is unspecified (OQ-12, linked to OQ-01). If it does, a run with any `qa_failed` object may never reach a terminal state without a human decision.
- Rule 2 hides a `qa_passed` object behind `budget_exhausted`; the per-object breakdown must show it.

## Provenance

IDEA v4.1 §10E (run states and roll-up), §10F (report), §15 T7 and T8, §16 (delivery rule), change C5.

## Related pages

- [Object states](object-states.md)
- [Cancellation propagation](../databricks-operations/cancellation-propagation.md)
- [Human signoff](human-signoff.md)
