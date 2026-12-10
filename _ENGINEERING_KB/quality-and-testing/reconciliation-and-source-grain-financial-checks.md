---
id: quality-and-testing.reconciliation-and-source-grain-financial-checks
title: Reconciliation, source-grain financial checks and audit traceability
category: quality-and-testing
audience: [qa, repair-qa, reporting]
authority: engineering guidance
idea_sections: ["§6", "§10F", "§11", "§15 T5"]
tags: [reconciliation, financial, source-grain, totals, audit, traceability, lineage]
qa_retrievable: true
---

# Reconciliation, source-grain financial checks and audit traceability

## Purpose and applicability

How QA proves totals and line rules, and how it checks that curated rows trace back to their inputs. Used by QA generation, QA repair and Reporting.

## Definitions and authority

- *Policy (IDEA §6, §11, T5):* line-level rules are validated at **source grain before aggregation**, and header-level financial totals are also checked.
- *Guidance:* **reconciliation** compares a target measure with the same measure recomputed from Bronze using the contract. **Audit traceability** checks that curated technical columns (for example `_run_id`, `_dev_revision_sha`) match the run and the sealed Development revision recorded by the backend, and that Bronze audit columns are present.

## Decision rules

1. For each source-grain financial rule, evaluate every qualifying Bronze line (after contract filters and decimal casts) and report violating lines.
2. Recompute header totals from Bronze lines with the contract's rounding point/mode; compare exactly unless the contract gives a tolerance.
3. Reconcile grand totals (sum over all keys) as a coarse check, and per key as the precise check.
4. Traceability: every curated row's `_run_id` equals the run; `_dev_revision_sha` equals the value the backend passes to QA as a job parameter. (QA receives the hash, never Development code.)
5. Bronze audit columns (`_ingest_run_id`, `_source_file`, `_file_sha256`, `_source_row_number`) exist and are non-null.

## Synthetic examples

*Example (illustrative).* Fictional deliveries: per-line rule "`charged` ≤ `quoted`" holds for all 1,204 lines; per-delivery totals match recomputation for all 498 deliveries; grand totals match → three `pass` assertions.

*Non-happy path.* Per-delivery totals all match, but 2 lines violate `charged ≤ quoted` (one over, one compensating under). The target-grain check passes; the source-grain check fails with both line keys. The object is `qa_failed`, correctly.

## Edge cases, failure conditions and escalation

- Lines that orphan (no header): include or exclude per contract; report count either way.
- Currency mix: if the contract is silent, `skipped` with reason, human review.
- Technical column names differ from the Phase 0.2 final names: use the contract's names.

## Provenance

IDEA v4.1 §6 (O02 line-level rules and claim totals), §10F (lineage preserved), §11, §15 T5.

## Related pages

- [Source-grain versus target-grain rules](../data-contracts/source-grain-vs-target-grain-rules.md)
- [Financial arithmetic](../transformation-rules/financial-arithmetic.md)
- [QA evidence format](qa-evidence-format.md)
