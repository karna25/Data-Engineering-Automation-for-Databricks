---
id: transformation-rules.idempotent-curated-writes
title: Idempotent curated writes, technical columns and rerun semantics
category: transformation-rules
audience: [planning, development, repair-development, backend-orchestrator]
authority: spec policy
spec_sections: ["§4A", "§6", "§10C", "§10D", "§15 T14", "§15 T17", "C3"]
tags: [merge, scoped-overwrite, idempotency, technical-columns, _pk, revision-lineage, rerun]
qa_retrievable: false
---

# Idempotent curated writes, technical columns and rerun semantics

## Purpose and applicability

Defines how Development writes the curated table so that reruns never duplicate rows or change grain unexpectedly. Used by Development and Development repair, and by the backend for rerun accounting.

## Definitions and authority

*Policy (Spec §6, C3):*
- Curated outputs use contract-approved **idempotent `MERGE` or scoped overwrite**, based on target grain and keys, **within the run's curated schema** (`poc_dev.run_<run_id>_curated`).
- Repeated Development jobs for the same input/version must not duplicate rows (T14).
- Deletion/replacement is limited to explicitly authorized targets. If merge keys are ambiguous, pause for clarification.
- Per-run schemas mean one run's write can never touch another run's data (T17).

*Guidance:*
- **`MERGE`**: upsert on the approved business key. Suits objects with a stable key.
- **Scoped overwrite**: replace the whole curated table (or a declared partition) of this run. Suits small objects or keyless rebuilds; scope must be the run's own table only.
- **Proposed curated technical columns** (final names in [per-run schemas](../../docs/platform/per-run-schemas.md)): `_pk` (key value built deterministically from the configured key columns), `_run_id`, `_created_at`, `_updated_at`, `_dev_revision_sha` (hash of the Development revision that wrote the row); a soft-delete column only if the DOMD requires it.
- **Immutable input/revision lineage**: each write is attributable to the Bronze file hashes of the run and the Development revision hash.

## Decision rules

1. Choose `MERGE` when the contract has a business key; scoped overwrite when the contract says the object is rebuilt in full.
2. `MERGE` matches on the business key only. Exclude technical columns from change detection, so a rerun with identical data updates nothing but `_updated_at` (or nothing at all, by design choice recorded in the contract).
3. Create the target table if it does not exist, in the run's curated schema only. Never `DROP` or write elsewhere; the static gate enforces this ([static pre-import gate](../notebook-security/static-pre-import-gate.md)).
4. Source duplicates on the key must be resolved by an explicit rule **before** `MERGE`; a `MERGE` with multiple source matches fails, and that failure is visible, not suppressed.
5. Rerun of the same revision on the same Bronze: same row count, same key set. A repaired revision rerun: rows reflect the new revision (`_dev_revision_sha` changes).
6. Exit with a structured JSON status (rows inserted/updated, revision hash). This is a technical signal, not proof of business correctness.

## Synthetic examples

*Example (illustrative).* Run `r7k2` curated table `depot_daily_load` with key (`depot_id`, `load_date`). First run inserts 120 rows. A rerun after an infrastructure retry inserts 0 and updates 0 business values: idempotent.

*Non-happy path.* Development appends with `mode("append")`. Rerun gives 240 rows. QA's key-uniqueness assertion fails (preserved as `qa_failed`), and end-to-end test T14 would fail. The static gate should flag unscoped append writes as a review warning where detectable.

## Edge cases, failure conditions and escalation

- Re-ingestion within the run replaces Bronze ([Bronze ingestion](../databricks-operations/bronze-ingestion-contract.md)); whether existing curated rows must then be rebuilt is open question OQ-13.
- Key change between revisions: a repair must not change the key; if needed, that is a contract change → clarification.
- Soft deletes: represented only if required; otherwise deleted source rows are simply absent from a scoped overwrite.

## Provenance

Spec §4A (Development principal writes only the run's curated schema), §6 (layering, idempotency), §10C, §10D, §15 T14 and T17, change C3. Technical columns from the Development notebook patterns in [reference patterns](../../docs/design/reference-patterns.md), proposed only.

## Related pages

- [Keys, grain and cardinality](../data-contracts/keys-grain-and-cardinality.md)
- [Per-run schema layout and retention](../databricks-operations/per-run-schema-layout-and-retention.md)
- [Anti-patterns and clarification triggers](anti-patterns-and-clarification-triggers.md)
