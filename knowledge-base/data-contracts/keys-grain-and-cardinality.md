---
id: data-contracts.keys-grain-and-cardinality
title: Business keys, target grain, cardinality and optional relationships
category: data-contracts
audience: [planning, development, qa, human-reviewer]
authority: engineering guidance
spec_sections: ["§1", "§6", "§10D", "§11", "§15 T2", "§15 T14"]
tags: [business-key, composite-key, grain, cardinality, optional-relationship, merge-key]
qa_retrievable: true
---

# Business keys, target grain, cardinality and optional relationships

## Purpose and applicability

Defines keys and grain, the two facts every curated object must get right. Used by Planning (contract), Development (merge key and joins) and QA (uniqueness, completeness, cardinality).

## Definitions and authority

- **Target grain** *(Policy, Spec §6)*: what one curated row represents. Flagship intent: O01 one row per `encounter_id`, O02 one row per `claim_id`; finalized in the sample datasets.
- **Business key** *(Guidance)*: the field or fields that identify one row at the target grain. A **composite business key** is several target fields that are unique only together.
- **Merge key** *(Policy, §6)*: the key used for idempotent `MERGE`; it comes from the approved object contract. If ambiguous, pause for clarification.
- **Cardinality** *(Guidance)*: the expected relationship between two tables on a join key: one-to-one, one-to-many, many-to-one, many-to-many.
- **Optional relationship** *(Guidance)*: a child row may have no parent (or a parent no child). The DOMD must say whether the curated object keeps unmatched rows.

## Decision rules

1. Grain and business key must be stated in the approved contract before Development starts. If only one of them is stated, check that it implies the other; if not, clarify.
2. The business key must be unique in the curated output. A duplicate is a QA assertion failure, not something Development hides with de-duplication ([anti-patterns](../transformation-rules/anti-patterns-and-clarification-triggers.md)).
3. Declare the expected cardinality of every join in the contract. Joining a driver table to a one-to-many table without aggregation changes grain; the contract must say how the many side is reduced.
4. Optional relationships: the DOMD chooses inner versus outer semantics. If silent and the choice changes row counts, clarify.
5. Composite keys: record field order; build any technical key (for example `_pk`) deterministically from the configured key list and separator.

## Synthetic examples

*Example (illustrative).* Fictional object "one row per `shipment_id`" built from `shipments` (driver, one row per shipment) and `parcels` (many per shipment). The contract aggregates parcels to shipment level before joining; output count equals distinct `shipment_id` in the filtered driver.

*Non-happy path.* `shipments.csv` contains `shipment_id = S-0042` twice with different dates. The DOMD gives no winner rule. Planning raises a clarification; if the run proceeds without one, the duplicate must surface as a QA uniqueness failure, not vanish.

## Edge cases, failure conditions and escalation

- Key values that differ only by whitespace or case: follow the DOMD trim/case rule; if none, clarify.
- Null in a key field: never a valid key; count and report.
- Many-to-many join declared: almost always a contract error; clarify.

## Provenance

Spec §1 (grain understanding), §6 (O01/O02 intended grains; pause on ambiguous merge keys), §10D, §11 (target-grain uniqueness), §15 T2 and T14.

## Related pages

- [Referential integrity and join explosion](referential-integrity-and-join-explosion.md)
- [Idempotent curated writes](../transformation-rules/idempotent-curated-writes.md)
- [Grain, completeness and cardinality checks](../quality-and-testing/grain-completeness-and-cardinality-checks.md)
