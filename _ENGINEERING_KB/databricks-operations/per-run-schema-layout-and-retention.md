---
id: databricks-operations.per-run-schema-layout-and-retention
title: Per-run schema layout, readers and writers, and retention
category: databricks-operations
audience: [backend-orchestrator, development, qa, human-reviewer]
authority: IDEA v4.1 policy
idea_sections: ["§4", "§6", "§10B", "§10F", "§15 T17", "§17", "C3", "C4"]
tags: [per-run-schema, bronze, curated, evidence, volume, staging, retention, run_id]
qa_retrievable: true
---

# Per-run schema layout, readers and writers, and retention

## Purpose and applicability

The physical layout every run uses. For the backend (provisioning), Development and QA (where to read and write) and reviewers.

## Definitions and authority

*Policy (IDEA §6, C3, C4):* each run gets its own schemas in `poc_dev`, created by the orchestrator after approval.

| Schema / volume | Contents | Writer | Readers |
| --- | --- | --- | --- |
| `poc_dev.run_<run_id>_bronze` | Raw Bronze tables + **staging volume** for uploaded CSVs | Orchestrator (deterministic ingestion) | Development, QA |
| `poc_dev.run_<run_id>_curated` | Curated object tables | Development principal | QA |
| `poc_dev.run_<run_id>_evidence` | **`qa_evidence`** volume with QA result files | QA principal | Orchestrator/backend |

- `<run_id>` is a short, Unity Catalog-safe identifier; its exact format is a §17 design-review item (OQ-14).
- **Retention:** earlier runs' schemas are **kept until the user explicitly deletes them**. Cleanup is a separate explicit user action and **never an agent tool** (§4, C3).

## Decision rules

1. Create all three schemas (and the two volumes) idempotently; log created versus reused.
2. Apply per-run grants immediately after creation ([grants](../notebook-security/service-principals-and-grants.md)).
3. Every notebook receives its run's schema names as job parameters; none are hard-coded.
4. No job of run A may reference run B's schemas; the static gate and grants both enforce it (T17).
5. No agent tool deletes schemas, volumes or tables of any run.

## Synthetic examples

*Example (illustrative).* Two runs on the same fixture, `r7k2` and `r8m4`, each get three schemas. `r8m4`'s Development MERGE writes only `run_r8m4_curated`; `run_r7k2_evidence` remains readable.

*Non-happy path.* `run_id` contains a hyphen that is unsafe in an unquoted identifier. Provisioning must reject the format before creating anything (format rules are part of OQ-14).

## Edge cases, failure conditions and escalation

- Schema exists from a crashed earlier attempt of the **same** run: reuse after verifying owner and grants; record "reused".
- Storage growth from many kept runs: a cost/retention risk for the user to manage (register R-07).

## Provenance

IDEA v4.1 §4 (no automatic deletion), §6 (per-run table), §10B, §10F (preserve schemas), §15 T17, §17 (retention, `<run_id>` format), changes C3 and C4.

## Related pages

- [Bronze ingestion contract](bronze-ingestion-contract.md)
- [Idempotent curated writes](../transformation-rules/idempotent-curated-writes.md)
- [QA evidence format](../quality-and-testing/qa-evidence-format.md)
