---
id: data-contracts.null-and-blank-semantics
title: Null, blank and placeholder semantics
category: data-contracts
audience: [planning, development, qa]
authority: engineering guidance
spec_sections: ["§6", "§10D", "§11"]
tags: [null, blank, empty-string, placeholder, default, required]
qa_retrievable: true
---

# Null, blank and placeholder semantics

## Purpose and applicability

Prevents silent loss of meaning when values are missing. Used by Planning to write contracts, by Development to type values, and by QA to assert required and default behavior.

## Definitions and authority

*Guidance:*
- **Null**: no value. In Bronze, nulls are rare because CSV fields become strings; a field absent from a short row is a file error, not a null.
- **Blank**: an empty string `""` in Bronze.
- **Whitespace-only**: a string such as `"  "`. Not blank until trimmed.
- **Placeholder text**: strings such as `NULL`, `N/A`, `-`, `0000`. They are values until a DOMD rule says they mean "missing".
- *Policy anchor (Spec §10D):* unknown expected null behavior is an **ambiguous specification** → human clarification.
- *Anti-pattern ([reference patterns](../../docs/design/reference-patterns.md)):* blanket null fill (for example all nulls → `""`) is forbidden unless the DOMD states the default per column.

## Decision rules

1. Preserve blank versus null into curated output unless the DOMD gives a conversion rule for that column.
2. A **Required = Y** target fails on null. Whether blank also fails depends on the DOMD; if silent, clarify.
3. Placeholder strings are converted to null only by an explicit DOMD rule naming the placeholder.
4. Numeric and date conversions: a blank source becomes null only if the DOMD allows null for that target; otherwise the row is a conversion failure that must be visible (QA can count it), never silently zero.
5. Defaults apply per column, from the DOMD. No global defaults.

## Synthetic examples

*Example (illustrative).* Fictional `parcels.weight_kg` is blank in 3 of 200 rows. The DOMD says "weight required; reject rows with blank weight into the exception list". Development writes those 3 rows to no curated table but the count is visible; QA asserts the documented exception count derived from Bronze, not from Development output.

*Non-happy path.* The DOMD says nothing about blank `delivery_note`. The field is optional and display-only, so Development preserves blank. If instead the field were Required = Y, Planning must clarify before Development runs.

## Edge cases, failure conditions and escalation

- `0` versus blank in an amount column: different meanings; never coerce blank to `0` without a rule.
- `"NULL"` appearing in a key column: a data-quality finding; do not drop rows silently.
- Date fields with `00000000`: placeholder; clarify unless defined.

## Provenance

Spec §6 (raw strings in Bronze; typing in curation by DOMD), §10D (unknown null behavior is ambiguous), §11 (cover nulls in QA). Anti-pattern from [reference patterns](../../docs/design/reference-patterns.md).

## Related pages

- [Source CSV and raw values](source-csv-and-raw-values.md)
- [Derivations, normalization and defaults](../transformation-rules/derivations-normalization-and-defaults.md)
- [Value, rule and boundary assertions](../quality-and-testing/value-rule-and-boundary-assertions.md)
