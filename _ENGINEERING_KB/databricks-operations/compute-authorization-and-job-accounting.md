---
id: databricks-operations.compute-authorization-and-job-accounting
title: Compute authorization and job-cap accounting
category: databricks-operations
audience: [backend-orchestrator, planning, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§10A", "§12A", "§12B", "§15 T9", "§17", "C7"]
tags: [compute, serverless, job-cap, accounting, ingestion-cap, timeout, model-vs-compute]
qa_retrievable: false
---

# Compute authorization and job-cap accounting

## Purpose and applicability

How compute is authorized and how submissions are counted against the caps. For the backend, Planning (forecasting), Reporting and the approving user. The agent-facing stop behavior is in [compute cap policy](../agent-policies/compute-cap-policy.md).

## Definitions and authority

*Policy (IDEA §12B, C7):*
- **Compute spend is separate from Claude's $5 cap.** Approval covers compute mode (serverless if supported/authorized, else an approved small fixed cluster), region/workspace, run-as identities, scope, job ceiling, per-job timeout and overall elapsed cap.
- **Counts toward the notebook job cap:** every Development or QA job submission: initial runs, reruns after repair, infrastructure retries.
- **Does not count twice:** a deduplicated resubmission after a lost response (same idempotency key).
- **Ingestion** has its own separate small cap.
- **Proposed configuration (pending approval, not an approved fact):** ≤ 14 notebook job submissions per run (4 initial + up to 8 repair reruns + 2 infrastructure retries), ≤ 2 ingestion attempts, 20 min per job, 90 min total elapsed (objects in parallel; jobs within an object in sequence).
- These are configurable safeguards, **not billing guarantees**. Never call Databricks "free" because Claude is capped.

## Decision rules

1. Increment the job counter when the submission is recorded, not when it finishes.
2. Scan rejections and refused submissions do not count (no job ran).
3. Elapsed time runs from the first chargeable Databricks action of the run (proposed; to confirm at design review) to the last job's terminal state.
4. Before each submission, check remaining jobs and remaining elapsed time ≥ the job's timeout (proposed; otherwise the job may be cut by the overall cap).

## Synthetic examples

*Example (illustrative).* Two objects, each Dev + QA once: 4 submissions; one infrastructure retry: 5. Remaining 9.

*Worked worst case (non-happy path, OQ-04).* One object, sequential: Dev initial + 2 Dev repair reruns + QA initial + 2 QA repair reruns = 6 jobs × 20 min = **120 min**, above the proposed **90 min** total cap. So the time cap can stop work before the repair bound is used, ending the run as `budget_exhausted`. This KB records the mismatch; it does not change either number.

## Edge cases, failure conditions and escalation

- Actual compute usage metrics unavailable: report "not observed"; never estimate as fact.
- A cap increase mid-run needs re-approval.

## Provenance

IDEA v4.1 §10A step 3 (show caps before approval), §12A (separate from model cap), §12B, §15 T9, §17 (profile to confirm), change C7. Worst-case arithmetic from the earlier v4.1 review (OQ-04).

## Related pages

- [Compute cap policy](../agent-policies/compute-cap-policy.md)
- [Approval envelope](../agent-policies/approval-envelope.md)
- [Notebook import and job lifecycle](notebook-import-and-job-lifecycle.md)
