---
id: databricks-operations.cancellation-propagation
title: Job cancellation propagation and cancellation_pending
category: databricks-operations
audience: [backend-orchestrator, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§3", "§8", "§10E", "§10F", "§15 T15", "C5"]
tags: [cancellation, cancellation_pending, cancelled, propagation, watcher, confirmation]
qa_retrievable: false
---

# Job cancellation propagation and `cancellation_pending`

## Purpose and applicability

What a user's cancel does, and how its outcome is recorded truthfully. For the backend, Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §10F, §10E, C5):*
- Cancellation calls Databricks Jobs cancellation for **all active jobs** of the run, stops new submissions, and sets the run to **`cancellation_pending`**.
- The run becomes **`cancelled`** only when Databricks confirms termination. If confirmation is unavailable, keep the truthful `cancellation_pending` observation; never claim successful termination.
- Stopping the graph is not enough; cancellation must reach Databricks (§8).

## Decision rules

1. On cancel: block new submissions first, then send cancel requests for every run ID in a non-terminal observed state, then set `cancellation_pending`.
2. The watcher keeps polling those runs; each confirmation is recorded.
3. When all are confirmed terminal → run `cancelled` (roll-up rule 1). Objects with work in flight → `cancelled`.
4. Cancellation of a job never triggers repair or retry.
5. **No timeout is defined for `cancellation_pending`** in IDEA v4.1 (open question **OQ-02**). Until decided, the run stays `cancellation_pending` and the UI shows which run IDs are unconfirmed and since when; this KB does not invent a timeout.

## Synthetic examples

*Example (illustrative).* Two jobs active. Cancel sent at 10:20; both observed terminated by 10:21 → `cancelled`.

*Non-happy path.* The Databricks API is unreachable after the cancel request. The run shows `cancellation_pending` with "2 runs unconfirmed since 10:20". No "cancelled" claim, no new submissions.

## Edge cases, failure conditions and escalation

- A job finishes successfully between the cancel request and confirmation: record its real result; the run is still `cancelled` by roll-up rule 1 once all are terminal; the per-object report shows the completed result.
- Restart during `cancellation_pending`: reconcile from Databricks first, then continue waiting.

## Provenance

IDEA v4.1 §3 (cancellation propagation as UX priority), §8 (Databricks-side cancellation), §10E (roll-up rule 1), §10F, §15 T15, change C5. Timeout gap from the earlier v4.1 review (OQ-02).

## Related pages

- [Run states and roll-up](../agent-policies/run-states-and-roll-up.md)
- [Notebook import and job lifecycle](notebook-import-and-job-lifecycle.md)
- [State ownership and reconciliation](../agent-policies/state-ownership-and-reconciliation.md)
