---
id: transformation-rules.aggregation-and-window-patterns
title: Grouping, line-to-header aggregation and window patterns
category: transformation-rules
audience: [planning, development, qa]
authority: engineering guidance
idea_sections: ["§6", "§11", "§15 T5"]
tags: [aggregation, group-by, line-to-header, window, row_number, ranking, nested]
qa_retrievable: true
---

# Grouping, line-to-header aggregation and window patterns

## Purpose and applicability

How to reduce many source rows to the target grain safely. Used by Development; QA uses it to understand which source-grain checks must run before aggregation.

## Definitions and authority

*Guidance:*
- **Line-to-header aggregation**: summarizing detail lines (for example amounts per line) into one header row per key.
- **Window pattern**: computing a value over a partition without collapsing rows (`row_number`, `rank`, running totals), often used for winner rules.
- **Nested pattern**: aggregate first in a subquery, then join to the driver, to avoid join explosion.
- *Policy (IDEA §6, §11):* validate line rules at source grain **before** aggregation.

## Decision rules

1. Aggregate the many side to the driver key **before** joining it to the driver.
2. Every aggregated measure states its function (sum, count, max) and filter in the contract.
3. Window-based winner selection needs a fully determined order (ties broken by a stated column). Otherwise clarify.
4. Count functions: say whether to count rows, distinct values, or non-null values.
5. Source-grain rules are evaluated on the line rows used in the aggregation, after the same filters.

## Synthetic examples

*Example (illustrative).*

```python
# Fictional: total charged per delivery, voided lines excluded, then joined to driver
from pyspark.sql import functions as F
lines = spark.table(f"{bronze}.delivery_lines").where("is_void <> 'Y'")
totals = lines.groupBy("delivery_id").agg(F.sum(F.col("charged").cast("decimal(14,2)")).alias("charged_total"))
deliveries = spark.table(f"{bronze}.deliveries").join(totals, "delivery_id", "left")
```

*Non-happy path.* Joining `delivery_lines` to `deliveries` first and summing after a further join to a one-to-many notes table doubles the totals. Reconciliation against source sums reveals it.

## Edge cases, failure conditions and escalation

- Header with no lines: total is null or zero only per the DOMD.
- Winner by latest date with equal dates: clarify the tie-break.
- Aggregating strings (for example concatenated list of codes): needs ordering and separator rules.

## Provenance

IDEA v4.1 §6 (O02 line-level amounts and claim-level totals), §11, §15 T5. Window/nested patterns are engineering guidance.

## Related pages

- [Source-grain versus target-grain rules](../data-contracts/source-grain-vs-target-grain-rules.md)
- [Financial arithmetic](financial-arithmetic.md)
- [Reconciliation and source-grain financial checks](../quality-and-testing/reconciliation-and-source-grain-financial-checks.md)
