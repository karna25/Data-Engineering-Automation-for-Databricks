---
id: domd.mapping-field-semantics
title: Mapping field semantics and transformation text
category: domd
audience: [planning, development, qa]
authority: engineering guidance
spec_sections: ["§6", "§10A", "§10C", "§11"]
tags: [domd, mapping, data-type, length, required, unique, consumer-api, transformation-text, N/A, lookup-tab]
qa_retrievable: true
---

# Mapping field semantics and transformation text

## Purpose and applicability

Explains what each mapping column means and how to read free-text transformations. Used by Planning (to build the object contract) and by Development and QA (each reading the **approved** contract independently).

## Definitions and authority

| Mapping element | Meaning *(Guidance)* |
| --- | --- |
| Target field name | Column in the curated table. Its spelling is a contract fact; do not rename. |
| Consumer API object / field name | Optional names a downstream consumer uses. Recorded for lineage only; they do not change the curated column name unless the DOMD says so. |
| Data type, length | Declared target type and maximum length. See [types and decimal precision](../data-contracts/types-and-decimal-precision.md). |
| Required (Y/N) | Target value must be non-null (and, if the DOMD says so, non-blank). Blank in this column means "not stated", not "N". |
| Unique (Y/N) | Target value must be unique across the object. A set of `Unique = Y` fields may form a **composite business key** only if the DOMD says they are a key together. |
| Bronze column / table | Where the raw value lands after deterministic ingestion. |
| Source field, label, length, type, table | The source-side declaration. Source types describe the system of origin; Bronze stores strings. |
| Transformation (free text) | The rule, in prose. |
| Join/filter condition | How rows are combined or restricted. |
| `N/A` source | The target value is derived or constant, not copied from a source field. |

*Transformation text styles (Guidance, abstracted):*

1. **"Populate as-is"**: copy the source value with only the type conversion the target type requires. Trimming is **not** implied unless stated ([raw values](../data-contracts/source-csv-and-raw-values.md)).
2. **Constant literal**: for example "Set to `ACTIVE`". Source is usually `N/A`.
3. **Lookup-then-concatenate**: convert one or more codes via a lookup, then join fields with a stated separator.
4. **"Refer to tab X"**: the rule lives on another worksheet (a rules or lookup tab). The referenced tab becomes part of the object contract.

A **sample mapping** tab, when present, is a worked illustration. It is evidence of intent but not a rule by itself; conflicts with the mapping rows are clarifications.

## Decision rules

1. Bind every target field to exactly one transformation style. If none fits, mark the field `REQUIRES_HUMAN_CLARIFICATION`.
2. `N/A` source plus no transformation text means the rule is missing: clarify. Do not default to null.
3. "Refer to tab X" where tab X does not exist, or the referenced row cannot be located, is a clarification.
4. A separator, literal or lookup named in text must be copied exactly (including case and spaces).
5. Required = Y with a source that can be blank needs an explicit blank rule from the DOMD; otherwise clarify.

## Synthetic examples

*Example (illustrative).* Fictional target `route_label`: transformation "Look up `region_code` in `Lookups/Regions`, then concatenate region name, `-`, `route_no`". Contract records: lookup `Regions` (from a source file, see [lineage and lookups](lineage-rule-ids-and-lookups.md)), separator `-`, inputs `region_code`, `route_no`.

*Non-happy path.* Target `priority_flag`, source `N/A`, transformation blank, Required = Y. Planning must raise a clarification; Development must not invent `'N'`.

## Edge cases, failure conditions and escalation

- Transformation text contradicts declared type (e.g. concatenation into a numeric field): clarify.
- Length shorter than real values: report; truncation is never silent.
- Unique = Y on a field that is a foreign key in the source: possible grain conflict; clarify.
- Consumer API names that collide with each other: record only; not a curation error.

## Provenance

Mapping patterns in [reference patterns](../../docs/design/reference-patterns.md); Spec §6 (visual-pattern inspiration: types, lengths, required/unique flags, transformations, join/filter conditions), §10A step 5 (unknown rules trigger clarification).

## Related pages

- [Lineage, rule IDs and lookups](lineage-rule-ids-and-lookups.md)
- [Ambiguity escalation and illustrative schema](ambiguity-escalation-and-illustrative-schema.md)
- [Derivations, normalization and defaults](../transformation-rules/derivations-normalization-and-defaults.md)
