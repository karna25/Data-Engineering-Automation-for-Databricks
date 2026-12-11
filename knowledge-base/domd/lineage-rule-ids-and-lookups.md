---
id: domd.lineage-rule-ids-and-lookups
title: Lineage, rule IDs, dependency graphs and the lookup data rule
category: domd
audience: [planning, development, qa, reporting, human-reviewer]
authority: engineering guidance
spec_sections: ["§1", "§9", "§10C", "§10F", "§11"]
tags: [lineage, rule-id, dependency-graph, lookup, hidden-dependency, source-inventory]
qa_retrievable: true
---

# Lineage, rule IDs, dependency graphs and the lookup data rule

## Purpose and applicability

Defines how every curated field and every business rule is traced back to source evidence, and how cross-object and cross-tab dependencies are recorded. Planning builds these structures; Development and QA cite rule IDs; Reporting shows lineage; QA evidence links each assertion to a rule ID.

## Definitions and authority

- **Lineage** *(Policy, Spec §1 "Trust", §10F)*: the chain source file → Bronze table/column → transformation rule → curated column. Preserved per run.
- **Rule ID** *(Guidance)*: a stable identifier for a business rule within the approved contract, for example `O01-R03`. If the DOMD supplies IDs, use them verbatim. If not, Planning assigns IDs in the approved contract and records the source cell for each. QA evidence uses rule IDs as the "DOMD rule reference" ([evidence format](../quality-and-testing/qa-evidence-format.md)).
- **Dependency graph** *(Guidance)*: nodes are source tables, lookup tables, rule tabs and objects; edges say "reads from" or "refers to". It is per object, with cross-object edges if one object's rule uses another object's output (none is assumed for the flagship).
- **Lookup data rule** *(Guidance, pending design-review approval)*: any lookup values a transformation needs **must exist in a source file listed in the source inventory**, not only inside the workbook. A lookup tab in the workbook may *describe* the lookup, but the data comes from an ingested source. This prevents hidden source dependencies and keeps all inputs in Bronze, hashed and lineage-tracked.

## Decision rules

1. Every target field in the approved contract has lineage to at least one Bronze column, or is marked derived/constant with its rule ID.
2. Every lookup used by a rule resolves to a source in the source inventory. If the values exist only in a workbook tab, Planning raises a clarification asking the user to supply the lookup as a source file (or to approve an exception, which is a scope change).
3. A cross-tab reference ("refer to tab X") adds an edge to the graph and copies the referenced rule text into the contract with its cell location.
4. A cycle in the dependency graph (object A needs B, B needs A) blocks both objects: clarify.
5. Development and QA must cite rule IDs in code comments and assertions respectively. QA assertions without a rule ID are allowed only for structural checks (grain, schema) and are labelled as such.

## Synthetic examples

*Example (illustrative).* Fictional `O01-R02`: "`region_name` from lookup `regions.csv` on `region_code`". Graph: `shipments` → `O01`, `regions` → `O01` (lookup). `regions.csv` appears in the source inventory, so the rule is complete.

*Non-happy path.* The workbook tab `Lookups` lists ten region codes and names, but no `regions` source file exists. Planning must not hard-code the ten pairs into the contract; it raises a clarification. Embedding them would create a hidden dependency that Bronze lineage, hashing and QA could not see.

## Edge cases, failure conditions and escalation

- Lookup source present but missing some codes used by data: this is a data-quality finding for QA, not a reason to edit the lookup.
- Rule IDs in the DOMD duplicated across objects: prefix with object ID in the contract, keep the original as an alias.
- Lineage to a source column absent from the uploaded file: intake/Planning finding; object cannot reach `contract_ready`.

## Provenance

Spec §1 (trust and lineage), §9 (decision log, retain exact DOMD rules), §10F (preserve source-to-target lineage); lookup data rule from [reference patterns](../../docs/design/reference-patterns.md), recorded as decision D-09 pending confirmation in the [register](../../docs/quality/knowledge-base-coverage.md#risk-and-decision-register).

## Related pages

- [Mapping field semantics](mapping-field-semantics.md)
- [Joins, filters and lookups](../transformation-rules/joins-filters-and-lookups.md)
- [QA evidence format](../quality-and-testing/qa-evidence-format.md)
