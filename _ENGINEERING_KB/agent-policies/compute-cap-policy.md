---
id: agent-policies.compute-cap-policy
title: Compute cap policy for agent roles
category: agent-policies
audience: [planning, repair-development, repair-qa, backend-orchestrator, reporting]
authority: IDEA v4.1 policy
idea_sections: ["§9", "§10D", "§12B", "§15 T9", "§17", "C7"]
tags: [compute-cap, job-cap, budget_exhausted, proposal, time-cap]
qa_retrievable: false
---

# Compute cap policy for agent roles

## Purpose and applicability

How agent roles behave around Databricks caps. Accounting mechanics are in [compute authorization and job accounting](../databricks-operations/compute-authorization-and-job-accounting.md).

## Definitions and authority

*Policy (IDEA §12B, C7) — proposal pending user approval, not an approved fact:* up to **14 notebook job submissions per run** (4 initial + up to 8 repair reruns + 2 infrastructure retries; idempotent resubmissions not double-counted), **2 ingestion attempts**, **20 min per job, 90 min total**, plus approved serverless or small cluster. Reaching a cap ends work as **`budget_exhausted`**. These are safeguards, not a financial spending guarantee.

## Decision rules

1. Agent roles cannot submit jobs directly; they request through typed tools, which enforce caps.
2. Before proposing a repair, check that a rerun is still possible within job and time caps; if not, do not spend model budget on the patch (record why).
3. Prefer finishing eligible work on other objects over extra repairs on one object when caps are tight (proposal for Phase 5 design).
4. Never ask to raise a cap as a normal step; a cap increase is a re-approval the user initiates or accepts.
5. On cap exhaustion: stop chargeable activity, preserve evidence, report which cap stopped work.

## Synthetic examples

*Example (illustrative).* 12 of 14 jobs used, 80 of 90 min elapsed. A Development repair is eligible, but rerun (timeout 20 min) would exceed the time cap. Repair role does not patch; object ends `budget_exhausted` with reason "elapsed cap".

*Non-happy path.* A role asks to retry an infrastructure failure a third time "because it's cheap". The proposal sizes the 14-job cap with 2 infrastructure retries, but IDEA v4.1 does not say whether those are a separate sub-cap or just part of the arithmetic (open question OQ-18). Until decided, the tool counts every retry against the 14-job total and needs the retry to be authorized; it never retries outside the cap.

## Edge cases, failure conditions and escalation

- The 120-minute sequential worst case versus the 90-minute cap (OQ-04): expect `budget_exhausted` in heavy-repair runs until design review decides.

## Provenance

IDEA v4.1 §9 (run manager enforces prerequisites), §10D (budget exhausted row), §12B, §15 T9, §17, change C7.

## Related pages

- [Compute authorization and job accounting](../databricks-operations/compute-authorization-and-job-accounting.md)
- [Model budget and pre-call check](model-budget-and-pre-call-check.md)
- [Failure classes](failure-classes.md)
