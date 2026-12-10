---
id: agent-policies.independent-object-progress
title: Independent object progress — continue eligible work, show blocked as blocked
category: agent-policies
audience: [planning, backend-orchestrator, reporting]
authority: IDEA v4.1 policy
idea_sections: ["§3", "§9", "§10C", "§10E", "§15 T8"]
tags: [independence, per-object, blocked, skipped, continue, isolation]
qa_retrievable: false
---

# Independent object progress — continue eligible work, show blocked as blocked

## Purpose and applicability

Ensures one object's failure does not stop or hide another's. For Planning, the backend and Reporting.

## Definitions and authority

*Policy (IDEA §3 step 7, §10C, §15 T8):* an individual failure must not silently stop independent, eligible work. A blocked dependent job becomes `skipped`/`blocked` with a reason, never `passed`.

- **Independent objects**: no rule of one reads the other's output (the flagship assumes O01 and O02 are independent; Phase 0.2 confirms).
- **Eligible work**: work whose prerequisites are met and which fits remaining approvals and caps.

## Decision rules

1. Schedule objects in parallel where caps allow; within an object, jobs run in sequence.
2. When an object fails or waits, keep processing the others.
3. Run-wide stops are only: cancellation, run-wide cap exhaustion, scope change (re-approval), or a run-wide infrastructure/permission block.
4. A dependent object whose prerequisite failed becomes `skipped` (or `blocked`) with the prerequisite named.
5. Reserve model budget for other objects ([pre-call check](model-budget-and-pre-call-check.md)).

## Synthetic examples

*Example (illustrative).* O-a Development hits a code exception and enters repair; O-b continues to QA and reaches `qa_passed` meanwhile.

*Non-happy path.* A planner stops the whole run because O-a needs clarification. Wrong: O-a goes to `awaiting_clarification`, O-b proceeds.

## Edge cases, failure conditions and escalation

- Shared Bronze ingestion failure: affects both objects → run-level block, not object-by-object retries.
- A hidden dependency discovered between objects: scope/contract change → reconcile and re-approve if material.

## Provenance

IDEA v4.1 §3 step 7, §9 (run manager prerequisites), §10C (continue independent objects), §10E, §15 T8.

## Related pages

- [Object states](object-states.md)
- [Run states and roll-up](run-states-and-roll-up.md)
- [Failure classes](failure-classes.md)
