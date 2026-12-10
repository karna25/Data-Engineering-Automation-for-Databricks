---
id: transformation-rules.financial-arithmetic
title: Financial arithmetic with exact decimals
category: transformation-rules
audience: [planning, development, qa]
authority: engineering guidance
idea_sections: ["§6", "§11", "§15 T5"]
tags: [financial, decimal, rounding, money, reconciliation, tolerance]
qa_retrievable: true
---

# Financial arithmetic with exact decimals

## Purpose and applicability

Rules for money and other exact quantities. Used by Development (calculation) and QA (independent recomputation).

## Definitions and authority

*Guidance:*
- **Exact decimal**: `DECIMAL(p,s)` arithmetic. Floating point (`double`) is not used for money.
- **Rounding mode**: half-up, half-even (banker's) or truncation. Must come from the DOMD.
- **Rounding point**: round per line then sum, or sum then round. Different results; must come from the DOMD.
- **Tolerance**: an allowed difference in reconciliation. Zero unless the DOMD states otherwise.
- *Policy (IDEA §11):* QA covers financial equations and reconciliations derived from the DOMD.

## Decision rules

1. Cast amounts from Bronze strings straight to decimal with the contract's precision and scale; never via double.
2. Keep full scale in intermediate sums; round once at the documented rounding point.
3. If rounding mode or point is missing and the values can differ, clarify.
4. Currency: never sum different currencies; if a currency column exists and the DOMD is silent on conversion, clarify.
5. Reconcile header totals to line sums with the documented tolerance (default zero).

## Synthetic examples

*Example (illustrative).* Lines 0.105 and 0.105, target scale 2. Round-per-line half-up gives 0.11 + 0.11 = 0.22; sum-then-round gives 0.21. The fictional DOMD says "round per line"; both Development and QA must use 0.22.

*Non-happy path.* Development uses `double`; the sum of 0.1 ten times becomes 0.9999999999. QA's decimal recomputation and equality check fail; the failure is a real assertion failure (preserved), not something to loosen with a tolerance.

## Edge cases, failure conditions and escalation

- Negative line amounts (credits): allowed only if stated.
- Overflow of declared precision: a failure-visible cast error, not truncation.
- Percentages: state whether `10` means 10% or 1000%.

## Provenance

IDEA v4.1 §6 (O02 financial totals), §11 (financial equations), §15 T5. Decimal and rounding rules are engineering guidance.

## Related pages

- [Types and decimal precision](../data-contracts/types-and-decimal-precision.md)
- [Aggregation and window patterns](aggregation-and-window-patterns.md)
- [Reconciliation and source-grain financial checks](../quality-and-testing/reconciliation-and-source-grain-financial-checks.md)
