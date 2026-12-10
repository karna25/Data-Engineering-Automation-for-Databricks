---
id: quality-and-testing.grain-completeness-and-cardinality-checks
title: Grain, key, completeness and join-cardinality checks
category: quality-and-testing
audience: [qa, repair-qa]
authority: engineering guidance
idea_sections: ["§6", "§11", "§15 T2", "§15 T14"]
tags: [grain, key-uniqueness, completeness, missing-rows, extra-rows, missing-columns, cardinality]
qa_retrievable: true
---

# Grain, key, completeness and join-cardinality checks

## Purpose and applicability

Structural assertions every QA notebook should include. Used by QA generation and QA repair.

## Definitions and authority

*Guidance (derived from IDEA §11 QA design expectations):*
- **Grain check**: curated row count equals distinct business-key count, and no key is null.
- **Completeness**: the set of curated keys equals the set of expected keys derived from Bronze after documented filters. **Missing rows** = expected minus observed; **extra rows** = observed minus expected.
- **Column completeness**: every declared target column exists with the declared type; **extra columns** beyond declared plus approved technical columns are reported.
- **Join cardinality check**: for each declared join, max rows per key on the "one" side is 1 after documented filters.

## Decision rules

1. Always assert key uniqueness and non-null key on the curated table.
2. Derive the expected key set from Bronze using only the contract (filters, trimming, soft-delete rules). Never read Development output to build expectations.
3. Report missing and extra rows with exact counts and a bounded key sample.
4. Schema check: compare names and types; technical columns are allowed by name list from the contract.
5. Cardinality: run on Bronze temp views to prove the contract's assumed cardinality holds in the data; a violation is reported even if the curated grain happens to look right.

## Synthetic examples

*Example (illustrative).* Expected keys from Bronze: 498 non-void shipments. Curated: 498 rows, 498 distinct keys, 0 missing, 0 extra → `pass` for grain and completeness.

*Non-happy path.* Curated has 500 rows and 498 distinct keys: grain `fail` with the two duplicated keys in the sample. QA does not try to decide which row is right; it reports.

## Edge cases, failure conditions and escalation

- Expected key derivation needs an undocumented filter: the assertion is `skipped` with reason "contract incomplete", and the gap goes to human review.
- Composite keys: compare tuples, not concatenated strings, unless the contract defines `_pk`.
- Trim rules: apply the same contract trim when deriving expected keys.

## Provenance

IDEA v4.1 §6 (assert primary-key uniqueness and source-to-target grain), §11, §15 T2 and T14.

## Related pages

- [Keys, grain and cardinality](../data-contracts/keys-grain-and-cardinality.md)
- [Value, rule and boundary assertions](value-rule-and-boundary-assertions.md)
- [QA evidence format](qa-evidence-format.md)
