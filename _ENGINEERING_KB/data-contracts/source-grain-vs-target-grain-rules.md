---
id: data-contracts.source-grain-vs-target-grain-rules
title: Source-grain versus target-grain rules
category: data-contracts
audience: [planning, development, qa]
authority: IDEA v4.1 policy
idea_sections: ["§6", "§11", "§15 T5"]
tags: [source-grain, target-grain, aggregation, line-level, validation-before-aggregation]
qa_retrievable: true
---

# Source-grain versus target-grain rules

## Purpose and applicability

Distinguishes rules that can be checked on the final curated table from rules that must be checked on source rows **before aggregation**. Used by Planning (tagging each rule), Development (applying line-level logic) and QA (choosing where to assert).

## Definitions and authority

*Policy (IDEA §6 "Important", §11, §15 T5):* business rules may need checking at **source grain before aggregation**; the solution must not defer every rule to target grain where required columns no longer exist.

- **Target-grain rule** *(Guidance)*: can be evaluated on one curated row (for example "total is non-negative", "key unique").
- **Source-grain rule** *(Guidance)*: refers to columns or rows that aggregation removes (for example "each line's paid amount ≤ its billed amount", "no line has a negative quantity").

## Decision rules

1. Tag every contract rule with `grain: source` or `grain: target`.
2. A rule is `source` if any column it uses is not present, unaggregated, in the curated output, or if the rule is about individual rows the target collapses.
3. QA evaluates `source` rules on Bronze (with the contract's filters and typing applied in a temp view) and `target` rules on curated output.
4. Header-level totals reconcile to the sum of qualifying lines; both the per-line rule and the total are asserted.
5. If a rule's grain is unclear from the DOMD, clarify; do not default to target grain.

## Synthetic examples

*Example (illustrative).* Fictional deliveries: `delivery_lines.charged ≤ delivery_lines.quoted` per line (source rule) and `delivery.charged_total = Σ charged` (target rule). A delivery with lines (+30, −10) passes a target check "total ≥ 0" but the source rule "no negative line" fails.

*Non-happy path.* QA is generated with only target-grain assertions. The −10 line is invisible. This is a QA design defect detectable at review: every `grain: source` rule in the contract must map to at least one source-grain assertion.

## Edge cases, failure conditions and escalation

- Source-grain rule over filtered rows: apply the same documented filters first.
- Rule needs both grains (line rule plus header total): two assertions.
- Lines without a header (orphans): count and report; the join rule decides inclusion.

## Provenance

IDEA v4.1 §6 (O02 line-level validation at source grain), §11 (verify source-grain conditions before aggregation), §15 T5.

## Related pages

- [Aggregation and window patterns](../transformation-rules/aggregation-and-window-patterns.md)
- [Reconciliation and source-grain financial checks](../quality-and-testing/reconciliation-and-source-grain-financial-checks.md)
- [Referential integrity and join explosion](referential-integrity-and-join-explosion.md)
