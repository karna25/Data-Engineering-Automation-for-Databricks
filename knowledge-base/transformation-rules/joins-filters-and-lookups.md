---
id: transformation-rules.joins-filters-and-lookups
title: Joins, filters and lookup validation
category: transformation-rules
audience: [planning, development, qa]
authority: engineering guidance
spec_sections: ["§1", "§6", "§10D", "§11"]
tags: [join, left-join, inner-join, filter, lookup, lookup-validation, trim-before-join]
qa_retrievable: true
---

# Joins, filters and lookup validation

## Purpose and applicability

Guidance for turning DOMD join/filter conditions and lookups into PySpark without changing grain or losing rows silently. Used by Development to write code and by QA to understand what the contract requires (QA derives its own checks; it never reads Development code).

## Definitions and authority

*Guidance:*
- **Driver table**: the table at the target grain that every other table joins onto.
- **Join type**: inner (keep only matches), left (keep all driver rows), anti (find non-matches for checks).
- **Filter placement**: a filter on a joined table belongs **before** a left join (or in the join condition); placing it in a `WHERE` after a left join turns the left join into an inner join.
- **Lookup validation**: checking that every code used has a lookup entry, and that the lookup has one row per code after its documented filter.
- *Policy anchor (Spec §10D):* an unknown join is an ambiguous specification → clarification.

## Decision rules

1. Identify the driver from the declared grain. Join all other tables onto it with the join type the DOMD states. If silent and it matters (optional relationship), clarify.
2. Apply documented key normalization (for example trim) to **both** sides before joining.
3. Apply filters on the joined table before the join when the intent is "attribute from the filtered subset".
4. Check lookup uniqueness on the join key after its filter. Duplicates → do not join; raise a contract issue.
5. Unmatched lookup codes: the DOMD decides (null, a stated default, or exclusion). Always count them.
6. Lookups come from ingested sources only ([lookup data rule](../domd/lineage-rule-ids-and-lookups.md)).

## Synthetic examples

*Example (illustrative, PySpark sketch, not a generated notebook):*

```python
# Fictional: attach region name to shipments, language filter applied first
regions_xx = spark.table(f"{bronze}.region_texts").where("lang = 'xx'")
shipments = spark.table(f"{bronze}.shipments")
joined = shipments.join(regions_xx, on="region_code", how="left")
```

*Non-happy path.* Writing `.join(region_texts, "region_code", "left").where("lang = 'xx'")` drops shipments whose region has no text row: a silent inner join. QA's completeness check (driver count versus curated count) exposes it.

## Edge cases, failure conditions and escalation

- Join on a composite key with one null part: no match; count and report.
- Key type mismatch (string versus number) after casting: cast both sides per contract; leading zeros make numeric casts dangerous.
- A filter value is described only as "active": the DOMD must list the literal values; otherwise clarify.

## Provenance

Development notebook patterns (left joins, flag/language filters) in [reference patterns](../../docs/design/reference-patterns.md); Spec §1, §6, §10D, §11 (join completeness).

## Related pages

- [Referential integrity and join explosion](../data-contracts/referential-integrity-and-join-explosion.md)
- [Derivations, normalization and defaults](derivations-normalization-and-defaults.md)
- [Anti-patterns and clarification triggers](anti-patterns-and-clarification-triggers.md)
