---
id: databricks-operations.notebook-import-and-job-lifecycle
title: Notebook import and job submit, poll, timeout and retry evidence
category: databricks-operations
audience: [backend-orchestrator, reporting, repair-development, repair-qa]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§7", "§8", "§9", "§10C", "§10F", "§12B", "§15 T10"]
tags: [import, jobs, submit, poll, run-id, timeout, retry, idempotency-key, watcher]
qa_retrievable: false
---

# Notebook import and job submit, poll, timeout and retry evidence

## Purpose and applicability

The life of one notebook revision from import to observed terminal state. For the backend run manager and job watcher, Reporting, and the repair roles (which consume bounded error observations).

## Definitions and authority

*Policy (IDEA §4A, §7, §8, §10F):*
- Import only approved immutable revisions with matching hashes into the allowlisted workspace folder (for example `/Workspace/<approved_root>/runs/<run_id>/`).
- Submit jobs with approved compute, the correct **run-as** principal, per-job timeout and job-cap checks.
- A **Python job watcher** polls outside long-running graph nodes, persists observations to SQLite, emits events and resumes the graph.
- **Idempotent submission keys**: a lost response must not duplicate a job.
- Record real Databricks run IDs, states, outputs, error traces and timings.

## Lifecycle *(steps; API names are `UNVERIFIED` until Phase 5/6)*

1. **Seal** revision (hash) → **scan** → **import** (hash check) → grant read/run to the run-as principal.
2. **Pre-submit checks**: object prerequisites (QA only after `dev_succeeded`), job cap, elapsed-time cap, compute approval, run-as ≠ orchestrator.
3. **Submit** with idempotency key = (run, object, notebook type, revision hash, attempt number). Record submission in SQLite **before** calling the API, then record the returned run ID.
4. **Poll** by the watcher with backoff; persist each observed state change.
5. **Terminal**: record result state, duration, exit value (bounded), error trace (bounded, redacted).
6. **Timeout**: per-job limit (proposed 20 min) → request cancellation; record "timed out" with the observed final state.
7. **Retry**: only infrastructure-class failures, only if authorized, counted against the job cap.

## Decision rules

1. If the API response is lost, query by idempotency key/run listing before resubmitting (restart reconciliation).
2. Retry evidence records: original run ID, failure class, retry run ID, cap counters after retry.
3. Error traces given to Repair are bounded and redacted, and belong to that notebook only.

## Synthetic examples

*Example (illustrative).* Submission `sub-41` recorded → API returns run ID `9001` → watcher observes running then terminated/success at 6m12s → exit value parsed → object `dev_succeeded`.

*Non-happy path.* Backend crashes after submit, before storing run ID. On restart it finds `sub-41` without a run ID, looks up active runs carrying the idempotency key, finds `9001`, and reconciles instead of submitting again (T10).

## Edge cases, failure conditions and escalation

- Job stuck pending for compute beyond the timeout: infrastructure class.
- Exit value missing for a Development job that completed: Development technical signal missing → treat as Development failure for investigation; never `dev_succeeded` by assumption.

## Provenance

IDEA v4.1 §4A item 7, §7 (run manager, watcher, recovery rule), §8 items 6–9, §9 item 8, §10C, §10F (restart), §12B, §15 T10.

## Related pages

- [Compute authorization and job accounting](compute-authorization-and-job-accounting.md)
- [Cancellation propagation](cancellation-propagation.md)
- [State ownership and reconciliation](../agent-policies/state-ownership-and-reconciliation.md)
