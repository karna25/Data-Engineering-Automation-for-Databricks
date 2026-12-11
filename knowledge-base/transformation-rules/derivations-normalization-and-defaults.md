---
id: transformation-rules.derivations-normalization-and-defaults
title: Conditional derivations, string normalization and mapping defaults
category: transformation-rules
audience: [planning, development, qa]
authority: engineering guidance
spec_sections: ["§6", "§10A", "§11"]
tags: [derivation, case-when, normalization, trim, concatenation, default, constant]
qa_retrievable: true
---

# Conditional derivations, string normalization and mapping defaults

## Purpose and applicability

How to implement and check derived fields, normalized strings and defaults from DOMD transformation text. Used by Development and QA (each from the approved contract).

## Definitions and authority

*Guidance:*
- **Conditional derivation**: a target value chosen by conditions (`CASE WHEN`). All branches, including "otherwise", must come from the DOMD.
- **String normalization**: trimming, case changes, separator handling, padding. Each is a rule, never an assumption.
- **Mapping default**: the value used when the source is null/blank/unmatched. Defaults are **per column** and must be stated.
- **Constant**: a literal from the DOMD for every row.
- *Policy anchor (Spec §6, §11):* do not encode hidden fixture-specific transformations; deterministic code is not a fixture-specific generator.

## Decision rules

1. Derivations list every branch and the else-branch. A missing else-branch is a clarification, not an implicit null.
2. Order of conditions matters; copy the DOMD order. Overlapping conditions without an order → clarify.
3. Normalize only as stated. "Populate as-is" means no trim and no case change.
4. Concatenation: use the exact separator; define null handling (skip the part, or null the whole) from the DOMD; if silent, clarify.
5. Defaults: apply the stated default only in the stated case (null, blank or unmatched). Blanket null fill is an anti-pattern.

## Synthetic examples

*Example (illustrative).* Fictional `service_band`: "if `weight_kg` < 2 then `LIGHT`; if < 20 then `STANDARD`; else `HEAVY`". Boundary values 2 and 20 fall into `STANDARD` and `HEAVY` respectively; QA tests both boundaries from Bronze rows.

*Non-happy path.* Text "band by weight: LIGHT / STANDARD / HEAVY" with no thresholds. Development must not invent 2 and 20; Planning clarifies.

## Edge cases, failure conditions and escalation

- Null weight in a banding rule: needs a stated branch.
- Case-insensitive comparisons on codes: only if the DOMD says codes are case-insensitive.
- Padding codes to a fixed length: only if stated; padding changes keys.

## Provenance

Transformation text styles in [reference patterns](../../docs/design/reference-patterns.md); Spec §6, §10A step 5, §11.

## Related pages

- [Mapping field semantics](../domd/mapping-field-semantics.md)
- [Null and blank semantics](../data-contracts/null-and-blank-semantics.md)
- [Value, rule and boundary assertions](../quality-and-testing/value-rule-and-boundary-assertions.md)
