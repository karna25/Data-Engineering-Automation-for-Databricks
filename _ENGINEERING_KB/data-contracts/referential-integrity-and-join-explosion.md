---
id: data-contracts.referential-integrity-and-join-explosion
title: Referential integrity, join explosion and reconciliation errors
category: data-contracts
audience: [planning, development, qa]
authority: engineering guidance
spec_sections: ["§6", "§11", "§15 T5"]
tags: [referential-integrity, orphan, join-explosion, one-to-many, reconciliation, language-filter]
qa_retrievable: true
---

# Referential integrity, join explosion and reconciliation errors

## Purpose and applicability

Shows how to detect rows that multiply or disappear in joins, and how to separate real reconciliation errors from missing requirements. Used by Planning, Development and QA.

## Definitions and authority

*Guidance:*
- **Referential integrity**: every child key value has a matching parent. Violations are **orphans**.
- **Join explosion**: a join returns more rows than the driver at the intended grain because the joined table has several rows per key. A classic trap is a **one-to-many description table** (for example one description per language) that must be filtered to one row per key before joining.
- **Row loss**: an inner join drops driver rows whose keys have no match.
- **Reconciliation error**: a total or count in the target does not equal the value computed from the source at the right grain.

## Decision rules

1. Before each join, compute (or have QA compute) distinct key counts and max rows per key on both sides. Max rows per key > 1 on the side expected to be "one" is an explosion risk.
2. If an attribute table is one-to-many, the DOMD must state the filter (for example language = a stated code) or reduction rule. If it does not, **clarify**; do not choose "first row".
3. Count driver rows before and after every join. A change in count not explained by a documented filter is an error.
4. Orphans: keep or drop **only** per the DOMD join rule; always count them.
5. Reconciliation differences are reported with their computation; QA does not invent a tolerance. Tolerances come from the DOMD.

## Synthetic examples

*Example (illustrative).* `region_texts` has two rows per `region_code` (languages `xx` and `yy`). The fictional DOMD says "use language `xx`". Filtering first keeps the shipment count unchanged after the join.

*Non-happy path.* The DOMD omits the language filter. A shipment count of 500 becomes 1,000 after the join. QA (if the run reached it) reports a grain failure; Planning should have raised a clarification because max rows per key was 2.

## Edge cases, failure conditions and escalation

- Keys that need trimming before they match: apply the DOMD trim rule before the join, then re-check integrity.
- Explosion hidden by a later `DISTINCT`: still an error if it changed values (for example sums) before the distinct.
- Orphans in a lookup: data-quality finding; never patch the lookup.

## Provenance

Data traps in [reference patterns](../../docs/design/reference-patterns.md); Spec §11 (join completeness, cardinality, reconciliations), §15 T5.

## Related pages

- [Keys, grain and cardinality](keys-grain-and-cardinality.md)
- [Joins, filters and lookups](../transformation-rules/joins-filters-and-lookups.md)
- [Reconciliation and source-grain financial checks](../quality-and-testing/reconciliation-and-source-grain-financial-checks.md)
