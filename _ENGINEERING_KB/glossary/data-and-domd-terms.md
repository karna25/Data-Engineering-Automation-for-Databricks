---
id: glossary.data-and-domd-terms
title: "Glossary: data and DOMD terms"
category: glossary
audience: [all-roles]
authority: IDEA v4.1 policy
idea_sections: ["§1", "§5", "§6", "§10A", "§11", "C3", "C6"]
tags: [glossary, domd, object-inventory, source-inventory, curated-object, bronze, grain, idempotency, technical-columns, mapping, lineage]
qa_retrievable: true
---

# Glossary: data and DOMD terms

## Purpose and applicability

Short, non-ambiguous definitions for data and DOMD vocabulary. For every role. Each entry points to the page that holds the full rule.

## Definitions and authority

| Term | Definition | Full rule |
| --- | --- | --- |
| **DOMD** | Data Object Mapping Document: one Excel workbook describing sources, objects, field mappings, joins, transformations, grain and rules | [Terminology](../domd/domd-terminology-and-object-model.md) |
| **Minimum supported DOMD structure** | Object inventory + source inventory + mapping sheets whose rows tie to object IDs; needed for deterministic object counting | [Minimum structure](../domd/minimum-supported-structure.md) |
| **Object inventory** | DOMD sheet listing each curated object's ID, name, target table and declared grain | [Minimum structure](../domd/minimum-supported-structure.md) |
| **Source inventory** | DOMD sheet listing the source files/tables the workbook relies on | [Minimum structure](../domd/minimum-supported-structure.md) |
| **Mapping (sheet/row)** | Field-level source-to-target definition; one row per target field in target-first layouts | [Mapping semantics](../domd/mapping-field-semantics.md) |
| **Source file / source table** | An uploaded CSV and the Bronze table ingested from it. Not a curated object | [Terminology](../domd/domd-terminology-and-object-model.md) |
| **Curated object** | Logical target data set with one grain; one curated Delta table, one Development and one QA notebook | [Terminology](../domd/domd-terminology-and-object-model.md) |
| **`N`** | Number of curated objects in scope; deterministic from the object inventory or user-confirmed; `unresolved` otherwise | [Minimum structure](../domd/minimum-supported-structure.md) |
| **Bronze** | Raw-string Delta tables of ingested CSVs plus audit columns, in the run's Bronze schema; no Silver layer | [Bronze ingestion](../databricks-operations/bronze-ingestion-contract.md) |
| **Target grain** | What one curated row represents (for example one row per key) | [Keys and grain](../data-contracts/keys-grain-and-cardinality.md) |
| **Source-grain validation** | Checking a rule on source rows before aggregation removes the columns or rows it needs | [Source versus target grain](../data-contracts/source-grain-vs-target-grain-rules.md) |
| **Idempotency** | Re-executing the same revision on the same input yields the same curated rows, no duplicates | [Idempotent writes](../transformation-rules/idempotent-curated-writes.md) |
| **Curated technical columns** | Proposed columns such as `_pk`, `_run_id`, `_created_at`, `_updated_at`, `_dev_revision_sha`; final names in Phase 0.2 | [Idempotent writes](../transformation-rules/idempotent-curated-writes.md) |
| **Lineage** | Traceable chain source file → Bronze column → rule → curated column | [Lineage and lookups](../domd/lineage-rule-ids-and-lookups.md) |
| **Rule ID** | Stable identifier of a business rule in the approved contract | [Lineage and lookups](../domd/lineage-rule-ids-and-lookups.md) |

## Decision rules

1. When a term is used in prompts, contracts or reports, use it exactly as defined here.
2. If a page and this glossary disagree, the topic page and IDEA v4.1 win; report the conflict.

## Synthetic examples

*Example (illustrative).* "Three source tables, `N = 2`" is correct usage. *Non-happy path:* "the parcels object" for a source table is incorrect and causes object-count confusion.

## Edge cases, failure conditions and escalation

- New terms introduced by Phase 0.2 (final sheet names) are added here after approval.

## Provenance

IDEA v4.1 §1, §5 (glossary category), §6, §10A, §11, changes C3 and C6.

## Related pages

- [Execution, identity and security terms](execution-identity-and-security-terms.md)
- [Governance and status terms](governance-and-status-terms.md)
