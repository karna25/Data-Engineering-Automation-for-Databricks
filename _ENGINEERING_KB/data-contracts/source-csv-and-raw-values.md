---
id: data-contracts.source-csv-and-raw-values
title: Source CSV contract, raw-string preservation and trimming
category: data-contracts
audience: [intake-service, backend-orchestrator, development, qa]
authority: IDEA v4.1 policy
idea_sections: ["§6", "§10B", "§11"]
tags: [csv, header, raw-string, schema-inference, leading-zeros, trimming, bronze]
qa_retrievable: true
---

# Source CSV contract, raw-string preservation and trimming

## Purpose and applicability

Defines what an uploaded CSV must look like and how its values are preserved before any business typing. Used by the intake service and deterministic Bronze ingestion (backend), and by Development and QA when they read Bronze.

## Definitions and authority

*Policy (IDEA §6 Bronze contract):*
- Bronze columns preserve original CSV values **as strings**, including **leading zeros** and **untrimmed business codes**.
- Typing and validation happen in Development curation according to the DOMD, not in ingestion.
- Ingestion rejects malformed headers, unsafe paths and unresolvable column collisions, and keeps input files immutable per run.

*Guidance:*
- **Header preservation**: the CSV header text is recorded exactly. A Bronze column name may be a safe normalized form, but the mapping from original header to Bronze column is stored in the ingestion log.
- **Schema inference caveat**: automatic type inference (by Spark, pandas or Excel) can strip leading zeros, turn `1E5` into a number, read `NA`/`NULL` as missing, convert dates by locale, and round long numeric IDs. Ingestion therefore **does not infer types**.

## Decision rules

1. Read every column as string. Disable inference.
2. Do not trim, case-fold or null-convert during ingestion. An empty field stays an empty string; the literal text `NULL` stays the text `NULL` ([null and blank semantics](null-and-blank-semantics.md)).
3. Header rules: no duplicate names after normalization, no empty header cells, no names that collide with technical columns (`_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256`, `_source_row_number`). Violations reject the file with a reason.
4. Encoding and delimiter are declared in the Phase 0.2 fixture rules; anything else is rejected, not guessed.
5. **Trimming** is a transformation decision. Development trims only where the DOMD says so or where a key rule requires it (for example "keys must be trimmed before joining"). QA checks trimming at the place the rule applies.

## Synthetic examples

*Example (illustrative).* `depots.csv` has `depot_code` values `00417` and `" 00418"`. Bronze stores `00417` and `" 00418"` unchanged. The fictional DOMD says "trim depot code before join"; Development trims in the curated query, and the curated key becomes `00418`.

*Non-happy path.* A CSV header is `id,Name,name`. After case-folding, two columns collide. Ingestion rejects the file with "column collision: Name/name"; this is an infrastructure-class input problem, not an AI repair case.

## Edge cases, failure conditions and escalation

| Case | Handling |
| --- | --- |
| Byte-order mark before the first header | Strip the BOM only; record it |
| Ragged rows (more fields than header) | Reject the file; report row numbers |
| Embedded newlines in quoted fields | Allowed if the CSV dialect supports quoting; `_source_row_number` counts logical records |
| Very long numeric IDs | Kept as text; type conversion is a DOMD decision |
| Trim needed but DOMD silent | Clarify if it changes keys or joins; otherwise preserve raw |

## Provenance

IDEA v4.1 §6 (Bronze contract), §10B (deterministic ingestion preserving raw text), §11 (deterministic controls). Inference caveats are engineering guidance.

## Related pages

- [Bronze ingestion contract](../databricks-operations/bronze-ingestion-contract.md)
- [Null and blank semantics](null-and-blank-semantics.md)
- [Keys, grain and cardinality](keys-grain-and-cardinality.md)
