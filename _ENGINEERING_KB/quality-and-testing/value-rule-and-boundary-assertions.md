---
id: quality-and-testing.value-rule-and-boundary-assertions
title: Expected-versus-actual value, business-rule, null, duplicate and boundary assertions
category: quality-and-testing
audience: [qa, repair-qa]
authority: engineering guidance
idea_sections: ["§9", "§10C", "§11", "§15 T7"]
tags: [expected-vs-actual, business-rule, negative-test, boundary, null-check, duplicate-check]
qa_retrievable: true
---

# Expected-versus-actual value, business-rule, null, duplicate and boundary assertions

## Purpose and applicability

How QA checks field values and rules. Used by QA generation and QA repair.

## Definitions and authority

- *Policy (IDEA §9, §11):* expected values are **independently derived from the approved DOMD contract and Bronze**, never from Development output, prompts or reasoning.
- *Guidance:* **negative check**: data that should be excluded or flagged is excluded or flagged. **Boundary check**: values exactly at thresholds, minimum/maximum lengths, zero and empty strings behave as the rule says.

## Decision rules

1. For each rule ID, compute expected values from Bronze temp views per the contract, join to curated by key, compare per row; report mismatch count and bounded sample.
2. Required fields: assert non-null (and non-blank if the contract says so).
3. Duplicates: assert none at the business key; if the contract has a winner rule, assert the winner was kept.
4. Boundaries: when a rule has thresholds, the assertion evaluates rows at, just below and just above the threshold **that exist in the data**; if none exist the boundary assertion is `skipped` with reason "no boundary rows in data" (QA cannot inject rows).
5. Negative checks: excluded categories (void, deleted, filtered) must be absent from curated output.
6. Compare decimals exactly; tolerances only from the contract.

## Synthetic examples

*Example (illustrative).* Rule `O99-R07`: `service_band` from weight thresholds. QA computes expected band from Bronze `weight_kg` for every row and compares; 0 mismatches → `pass`.

*Non-happy path.* 3 rows have expected `HEAVY` but curated `STANDARD` at exactly 20.000 kg. Assertion `fail` with the 3 keys. This is a real assertion failure: preserved, no automatic repair ([outcome classification](qa-outcome-classification.md)).

## Edge cases, failure conditions and escalation

- Contract rule ambiguous at QA time: do not choose an interpretation silently; mark the assertion `skipped` with the ambiguity and route to human review.
- Value differs only by trailing spaces: fail or pass strictly per contract trim rules.

## Provenance

IDEA v4.1 §9 (QA role), §10C, §11 (nulls, duplicates, boundary values), §15 T7. Boundary/negative check practice is engineering guidance.

## Related pages

- [Derivations, normalization and defaults](../transformation-rules/derivations-normalization-and-defaults.md)
- [Grain, completeness and cardinality checks](grain-completeness-and-cardinality-checks.md)
- [Injected-input testing and the eval boundary](injected-input-testing-and-eval-boundary.md)
