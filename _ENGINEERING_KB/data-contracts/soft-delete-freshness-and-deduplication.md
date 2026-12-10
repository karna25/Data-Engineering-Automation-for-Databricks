---
id: data-contracts.soft-delete-freshness-and-deduplication
title: Soft-delete flags, freshness and deduplication
category: data-contracts
audience: [planning, development, qa]
authority: engineering guidance
idea_sections: ["§5", "§6", "§10D"]
tags: [soft-delete, deleted-flag, freshness, deduplication, winner-rule]
qa_retrievable: true
---

# Soft-delete flags, freshness and deduplication

## Purpose and applicability

Covers three rules that change which source rows count: soft deletes, freshness expectations and duplicates. Used by Planning, Development and QA.

## Definitions and authority

*Guidance:*
- **Soft-delete flag**: a source column marking a row as logically deleted while it remains in the file. Reference patterns show such flags must be filtered.
- **Freshness**: an expectation about how recent the data is (for example "extract date within the last day"). IDEA §5 lists source freshness expectations as data-contract knowledge; for synthetic fixtures this is a declared attribute, not a live check.
- **Duplicate**: two or more source rows with the same business key. **Exact duplicate**: identical in every business column.
- **Winner rule**: the DOMD rule that picks which duplicate survives (for example "latest `updated_at`").

## Decision rules

1. Filter soft-deleted rows only where the DOMD says so; record the flag column and values in the contract. If a flag exists but the DOMD is silent, clarify.
2. A curated soft-delete column (for example `_is_deleted`) is added only if the DOMD requires deletes to be represented ([idempotent curated writes](../transformation-rules/idempotent-curated-writes.md)).
3. Duplicates need an explicit winner rule or `REQUIRES_HUMAN_CLARIFICATION`. **Silent `dropDuplicates` on the key is an anti-pattern.**
4. Exact duplicates may be collapsed only if the DOMD says exact duplicates are noise; the count collapsed is still reported.
5. Freshness rules in synthetic fixtures are checked against the declared extract metadata, never the wall clock, so results are reproducible.

## Synthetic examples

*Example (illustrative).* `parcels.is_void = "Y"` marks voided parcels; the fictional DOMD says "exclude void parcels". Development filters them; QA independently counts non-void parcels in Bronze and compares.

*Non-happy path.* Two `depots` rows share `depot_code = 00417` with different names and no winner rule. Development must not pick one; Planning clarifies, and if unresolved the object stays `awaiting_clarification`.

## Edge cases, failure conditions and escalation

- Flag values with mixed case (`y`, `Y`, `Yes`): the DOMD lists accepted values; others are findings.
- Deleted parent with live children: the DOMD decides; clarify if silent.
- Winner rule depends on a timestamp with ties: clarify the tie-break.

## Provenance

Data traps from abstracted reference patterns (Phase 0.1 prompt §2A: soft-delete flags; silent `dropDuplicates` anti-pattern); IDEA v4.1 §5 (source freshness expectations), §6 (synthetic duplicates variant), §10D (ambiguity).

## Related pages

- [Keys, grain and cardinality](keys-grain-and-cardinality.md)
- [Anti-patterns and clarification triggers](../transformation-rules/anti-patterns-and-clarification-triggers.md)
- [Grain, completeness and cardinality checks](../quality-and-testing/grain-completeness-and-cardinality-checks.md)
