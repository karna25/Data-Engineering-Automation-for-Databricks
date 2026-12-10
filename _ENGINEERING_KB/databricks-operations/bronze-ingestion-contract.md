---
id: databricks-operations.bronze-ingestion-contract
title: Deterministic Bronze ingestion contract
category: databricks-operations
audience: [backend-orchestrator, development, qa]
authority: IDEA v4.1 policy
idea_sections: ["§6", "§8", "§10B", "§11", "§12B", "C3", "C7"]
tags: [bronze, ingestion, audit-columns, raw-string, staging, replace, ingestion-cap]
qa_retrievable: true
---

# Deterministic Bronze ingestion contract

## Purpose and applicability

How uploaded CSVs become Bronze tables. Implemented by the backend in Phase 1 with repository-versioned code; read by Development and QA to understand Bronze.

## Definitions and authority

*Policy (IDEA §6 Bronze contract, §10B, §12B):*
- Ingestion is **deterministic, repository-versioned** Python/Databricks code run by the orchestrator, **not** an AI-generated notebook.
- Bronze columns are **strings** preserving raw CSV values, plus technical audit columns: **`_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256`, `_source_row_number`**.
- Reject malformed headers, unsafe paths and unresolvable column collisions; input files immutable per run.
- **Re-ingestion within the same run replaces** that run's Bronze table; it never appends.
- Ingestion has its own cap: **2 ingestion attempts per run** (proposal pending approval, C7).

## Decision rules

1. Stage the uploaded file into the run's staging volume; record its SHA-256 before and after staging (must match).
2. Ingest one Bronze table per source file, all columns as string, no inference ([raw values](../data-contracts/source-csv-and-raw-values.md)).
3. `_source_row_number` is the 1-based logical record number in the file, excluding the header.
4. Return verified row counts, the column mapping (original header → Bronze column), and an ingestion log.
5. Row count in Bronze must equal logical records in the file; mismatch → ingestion failure (infrastructure class), not AI repair.
6. Replacement on re-ingestion is atomic per table where the platform supports it (`UNVERIFIED`).

## Synthetic examples

*Example (illustrative).* `parcels.csv` (1,204 records, SHA-256 `c0de…`) → `run_r7k2_bronze.parcels` with 1,204 rows, every `_file_sha256 = c0de…`, row numbers 1..1,204.

*Non-happy path.* The first ingestion attempt times out after writing half the rows. The second attempt **replaces** the table (no 1.5× rows). If the second also fails, the ingestion cap is reached → `budget_exhausted` for the run, evidence kept.

## Edge cases, failure conditions and escalation

- Re-ingestion after Development already wrote curated rows: curated output may be stale relative to new Bronze. Handling is **open question OQ-13**.
- Unsafe file name (`../x.csv`): rejected before staging.

## Provenance

IDEA v4.1 §6 (Bronze contract), §8 item 5, §10B, §11 (deterministic controls), §12B (separate ingestion cap), changes C3 and C7.

## Related pages

- [Source CSV and raw values](../data-contracts/source-csv-and-raw-values.md)
- [Per-run schema layout](per-run-schema-layout-and-retention.md)
- [Compute authorization and job accounting](compute-authorization-and-job-accounting.md)
