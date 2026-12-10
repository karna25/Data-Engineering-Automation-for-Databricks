---
id: data-contracts.types-and-decimal-precision
title: Types, lengths and decimal precision
category: data-contracts
audience: [planning, development, qa]
authority: engineering guidance
idea_sections: ["§6", "§11", "§15 T5"]
tags: [types, decimal, precision, scale, dates, length, casting]
qa_retrievable: true
---

# Types, lengths and decimal precision

## Purpose and applicability

Defines how string Bronze values become typed curated values without silent loss. Used by Development (casting) and QA (checking casts and financial values).

## Definitions and authority

- *Policy (IDEA §6):* conversion to typed business columns happens in Development curation according to the DOMD.
- *Guidance:* **money and quantities use exact decimals** (`DECIMAL(p,s)`), never binary floating point. Precision `p` and scale `s` come from the DOMD; if missing, clarify for amounts and keys.
- *Guidance:* **length** is a maximum; values that exceed it are reported, never silently truncated.
- *Guidance:* **dates and timestamps** need an explicit input format and time zone. Ambiguous formats (`03/04/2026`) need a DOMD rule.

## Decision rules

1. Cast with a failure-visible method: a value that fails to cast is counted and surfaced, not turned into null unnoticed. (Spark behavior for failed casts depends on ANSI mode settings — `UNVERIFIED — confirm during design review` for the chosen runtime.)
2. Decimal scale on intermediate arithmetic: compute at source scale, then round once to the target scale with the DOMD rounding mode ([financial arithmetic](../transformation-rules/financial-arithmetic.md)).
3. Integer-looking identifiers stay strings unless the DOMD types them numeric; leading zeros matter.
4. Boolean targets need a mapping table (`Y/N`, `1/0`, `true/false`) from the DOMD.
5. A declared length shorter than real data is a contract issue; clarify rather than truncate.

## Synthetic examples

*Example (illustrative).* `weight_kg = "12.3456"`, target `DECIMAL(12,3)`, rounding "half-up". Curated value `12.346`. QA independently computes the same from Bronze using the contract rule.

*Non-happy path.* `charge_amount = "1,250.00"` with a thousands separator. The DOMD does not say whether separators are allowed. The cast fails visibly; Planning clarifies; Development does not strip commas by guesswork.

## Edge cases, failure conditions and escalation

- Negative amounts: allowed only if the DOMD says so; otherwise a QA boundary check.
- Scientific notation in an amount field: reject or clarify.
- Time-zone-less timestamps compared across sources: clarify the zone.

## Provenance

IDEA v4.1 §6 (typing in curation), §11 (boundary values, financial equations), §15 T5. Casting and precision rules are engineering guidance. Spark cast/ANSI behavior is `UNVERIFIED — confirm during design review`.

## Related pages

- [Financial arithmetic](../transformation-rules/financial-arithmetic.md)
- [Null and blank semantics](null-and-blank-semantics.md)
- [Value, rule and boundary assertions](../quality-and-testing/value-rule-and-boundary-assertions.md)
