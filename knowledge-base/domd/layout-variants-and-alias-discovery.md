---
id: domd.layout-variants-and-alias-discovery
title: Layout variants, grouped headers and alias discovery
category: domd
audience: [intake-service, planning, development, qa]
authority: engineering guidance
spec_sections: ["§4", "§6", "§10A", "§17"]
tags: [domd, worksheet-layout, grouped-header, two-row-header, alias, target-first]
qa_retrievable: true
---

# Layout variants, grouped headers and alias discovery

## Purpose and applicability

Explains how to read DOMD worksheets without assuming one universal template. Used by the deterministic intake service (header discovery) and by Planning, Development and QA when they read a resolved contract. Final aliases are defined by the intake service.

## Definitions and authority

- **Target-first layout** *(Guidance, from [reference patterns](../../docs/design/reference-patterns.md))*: one mapping sheet per object, **one row per target field**.
- **Grouped two-row header** *(Guidance)*: a top row of merged **band labels** over a second row of column labels. Three bands appear left to right:
  1. *Target/consumer band*: target field name, consumer API object name, consumer API field name, data type, length, required (Y/N), unique (Y/N).
  2. *Bronze landing band*: Bronze column name, Bronze table name.
  3. *Source-system band*: source field name, field label, length, data type, source table, transformation (free text), join/filter condition.
- **Single-header layout** *(Guidance)*: one header row, no bands; band membership is inferred from column names.
- **Alias** *(Guidance)*: an accepted alternative spelling of a sheet or column name (for example `object_id`, `Object ID`, `Obj ID`). The alias list is maintained by the intake service.
- *Policy (Spec §4, §10A):* flexible interpretation is allowed **within** the minimum supported structure; universal DOMD format support is out of scope.

## Decision rules

1. Normalize candidate header text (trim, collapse whitespace, case-fold, drop punctuation) before alias matching. Keep the original text for evidence.
2. Detect a grouped header when row 1 contains merged cells spanning several columns and row 2 has a label in most columns. Qualify each column label with its band (for example `target.data_type` versus `source.data_type`), because the same label appears in two bands.
3. In a single-header layout, a repeated label (two `Data Type` columns) is **ambiguous**: report it; do not assign bands by position alone unless the intake alias list defines the order.
4. A column is matched only by an approved alias. Unmatched columns are kept and reported as "unrecognized", never dropped silently.
5. Hidden rows/columns and comment cells are reported as findings; intake does not decide whether they matter.

## Synthetic examples

*Example (illustrative).* A fictional `Map_Shipment` sheet: row 1 merged bands "TARGET", "BRONZE", "SOURCE"; row 2 labels `Field`, `Type`, `Len`, `Req`, `Uniq`, `Bronze Col`, `Bronze Table`, `Src Field`, `Src Type`, `Src Table`, `Transformation`, `Join/Filter`. Intake qualifies `Type` as `target.data_type` and `Src Type` as `source.data_type`.

*Non-happy path.* A single-header sheet with columns `Field, Type, Table, Type, Rule`. The two `Type` columns cannot be bound safely; intake reports the ambiguity and Planning asks the user which is the target type.

## Edge cases, failure conditions and escalation

- Merged cells that span both header rows: treat the label as a column label with no band.
- Header starts on row 3 after a title banner: allowed if the intake rules define a header search window; otherwise report.
- Two sheets both look like mapping sheets for the same object: report; Planning reconciles.
- Escalation: unresolved header binding becomes an intake finding; if it affects a required field after approval, Planning raises `awaiting_clarification`.

## Provenance

Mapping-workbook patterns in [reference patterns](../../docs/design/reference-patterns.md); Spec §4 (flexible interpretation within the minimum structure), §6 (visual-pattern inspiration only), §17 (final worksheet/column variations).

## Related pages

- [Minimum supported structure](minimum-supported-structure.md)
- [Mapping field semantics](mapping-field-semantics.md)
- [Illustrative mapping schema and escalation](ambiguity-escalation-and-illustrative-schema.md)
