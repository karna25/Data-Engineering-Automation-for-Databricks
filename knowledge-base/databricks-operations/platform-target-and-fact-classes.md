---
id: databricks-operations.platform-target-and-fact-classes
title: Platform-neutral Databricks target and observed facts versus examples
category: databricks-operations
audience: [backend-orchestrator, planning, reporting, human-reviewer]
authority: spec policy
spec_sections: ["§4", "§6", "§7", "§9", "§13", "§15", "§17"]
tags: [databricks, unity-catalog, poc_dev, platform-neutral, observed-fact, illustrative, evidence-gate]
qa_retrievable: true
---

# Platform-neutral Databricks target and observed facts versus examples

## Purpose and applicability

States what the POC assumes about Databricks and how to label any statement about it. For the backend, Planning, Reporting and reviewers.

## Definitions and authority

*Policy (Spec §4, §6, §13, §17):*
- Target: **Databricks with Unity Catalog, Delta, PySpark and Jobs**, accessed through the Databricks Python SDK as the orchestrator principal. **No cloud-vendor-specific assumption.**
- Default catalog: **`poc_dev`** (sandbox). No production access; nothing outside the sandbox.
- Layers: Bronze → curated Delta; **no Silver layer**.
- Workspace, account, compute type, egress policy and paths are design-review items; any unapproved setting is a **proposed** design choice, not a statement that the environment has it.

*Fact classes (Guidance, from Spec §9 evidence gate and §15):*

| Class | Meaning | Example label |
| --- | --- | --- |
| **Observed** | Returned by Databricks for a real job/run and recorded in SQLite | "Run 123 state TERMINATED/SUCCESS (observed)" |
| **Mocked** | Produced by a test double | "mocked" |
| **Illustrative** | Written in docs to explain | "illustrative" |
| **Unverified** | Product capability claimed without inspected documentation | `UNVERIFIED — confirm during design review` |

## Decision rules

1. Only observed facts may support statements of execution, state or success.
2. An LLM statement ("the job succeeded") is never a fact; the ledger is.
3. Every KB example about Databricks state is illustrative unless it quotes a ledger record.
4. Exact Databricks state names, API fields and limits are `UNVERIFIED` until checked against a live workspace.

## Synthetic examples

*Example (illustrative).* Report line: "O99 Development job: run ID recorded, result state observed as success at 10:04; QA job: evidence verified." Each item links to ledger rows.

*Non-happy path.* Reporting writes "all jobs succeeded" while one QA job has no observed terminal state. That violates the evidence gate; the report must show "state not yet observed".

## Edge cases, failure conditions and escalation

- Databricks API unreachable: no new facts; the run keeps its last observed facts and marks the gap.

## Provenance

Spec §4 (sandbox only), §6 (real data platform), §7, §9 item 9 (evidence gate), §13, §15 (test categories), §17.

## Related pages

- [Per-run schema layout and retention](per-run-schema-layout-and-retention.md)
- [Notebook import and job lifecycle](notebook-import-and-job-lifecycle.md)
- [State ownership and reconciliation](../agent-policies/state-ownership-and-reconciliation.md)
