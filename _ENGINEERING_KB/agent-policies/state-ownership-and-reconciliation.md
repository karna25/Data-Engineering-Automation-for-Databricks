---
id: agent-policies.state-ownership-and-reconciliation
title: State ownership — SQLite ledger, LangGraph checkpoints and the job watcher
category: agent-policies
audience: [backend-orchestrator, planning, reporting, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§3", "§7", "§9", "§10E", "§10F", "§13", "§15 T10"]
tags: [sqlite, ledger, langgraph, checkpoint, watcher, reconciliation, restart, idempotency]
qa_retrievable: false
---

# State ownership — SQLite ledger, LangGraph checkpoints and the job watcher

## Purpose and applicability

Who owns which truth, and how to recover after a crash. For the backend run manager, job watcher and graph design (Phase 5), Reporting and reviewers.

## Definitions and authority

*Policy (IDEA §7, §9, §10E, §10F):*
- **SQLite factual ledger** (authoritative): authorizations, job submission IDs, Databricks job states, source/artifact hashes, job outputs, spend, object and run status, QA manifests, signoff.
- **LangGraph checkpoint** (workflow position only): active object, next node, selected tool action, bounded decision summaries, artifact references. **Not** a second factual ledger.
- **Python job watcher**: polls Databricks outside long-running graph nodes; persists observations to SQLite; emits events; resumes the graph; handles restart and cancellation; prevents duplicate submissions.
- No PostgreSQL. Local deployment, single user.

## Decision rules

1. Facts are written to SQLite first; checkpoints may reference them, never duplicate them as truth.
2. **Conflict rule:** if a checkpoint disagrees with SQLite or Databricks, reconcile Databricks job facts into SQLite **first**, then resume or rebuild graph position from persisted facts.
3. Graph nodes submit or await work; they never busy-loop for hours.
4. Use idempotent submission keys; after restart, query live Databricks state before any resubmission.
5. Never store private chain-of-thought; store bounded decision summaries.

## Synthetic examples

*Example (illustrative).* Checkpoint says "next: await O-a Dev job"; SQLite shows the job observed `success` at 10:04 (watcher ran while the graph was idle). On resume, the graph advances to QA for O-a.

*Non-happy path.* Checkpoint says "submit O-b QA"; SQLite shows a QA submission already recorded with no run ID (crash). Reconcile from Databricks first; if the job exists, attach it; only if it provably does not exist, submit with the same idempotency key.

## Edge cases, failure conditions and escalation

- SQLite and Databricks disagree (job missing in Databricks): record "not found" as an observation; human review if it affects status.
- Checkpoint store corrupt: rebuild position from SQLite facts.

## Provenance

IDEA v4.1 §3 (deployment), §7 (responsibility boundaries, conflict and recovery rule), §9 item 5, §10E (source of truth), §10F (restart), §13, §15 T10.

## Related pages

- [Notebook import and job lifecycle](../databricks-operations/notebook-import-and-job-lifecycle.md)
- [Cancellation propagation](../databricks-operations/cancellation-propagation.md)
- [Run states and roll-up](run-states-and-roll-up.md)
