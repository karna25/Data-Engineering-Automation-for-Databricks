---
id: quality-and-testing.injected-input-testing-and-eval-boundary
title: Where injected-input testing lives — sample-data variants and the offline evaluator
category: quality-and-testing
audience: [qa, planning, human-reviewer, offline-evaluator-maintainer]
authority: spec policy
spec_sections: ["§2", "§6", "§11", "§15 T16", "C1", "C10"]
tags: [fixtures, eval, answer-keys, injected-input, mutation, leakage]
qa_retrievable: true
---

# Where injected-input testing lives — `sample-data/` variants and the offline evaluator

## Purpose and applicability

Explains why runtime QA notebooks never inject test data, and where that kind of testing happens instead. Used by QA (to know what it must not do), Planning, reviewers and whoever maintains the offline evaluator.

## Definitions and authority

*Policy (Spec §6, §11, C1, C10):*
- **`sample-data/`** holds only **uploadable inputs**: DOMD workbooks, CSVs, data dictionaries, relationship notes, including deliberately problematic variants (missing column, wrong join key, duplicates, nulls, source-grain traps, schema mismatches, boundary values, a DOMD without an object inventory). Nothing in `sample-data/` may state or imply the expected result.
- **`eval/`** holds everything that reveals expected results: expected row counts/keys, business-rule outcomes, scenario answer keys, mutation scripts, mutated targets and the evaluator. It is **outside** the runtime KB, the agent's context and tool access.
- Runtime QA is **read-only** and checks the real curated output; injected-input tests are done by uploading a different fixture variant as a separate run, and by the offline evaluator.

## Decision rules

1. To test behavior on bad data, use a `sample-data/` variant as the run's input. Never put synthetic rows inside a QA notebook to feed Development.
2. Runtime KB files contain **no answer keys or evaluator expected outcomes**. Verification checks this ([coverage](../../docs/quality/knowledge-base-coverage.md#verification-summary)).
3. The offline evaluator may read a run's curated output and `eval/` answer keys; runtime tools may not (T16).
4. Mutation testing (deliberately corrupting a target to see QA/evaluator detect it) is an `eval/` activity.

## Synthetic examples

*Example (illustrative).* To test duplicate handling, the sample datasets include a fictional `sample-data/` variant where one key repeats. A run on that variant should either clarify (no winner rule) or produce a preserved QA failure. The expected outcome for that scenario lives only in `eval/`.

*Non-happy path.* A reviewer adds an expected row count for a fictional object `O99` to a KB page as a convenience. That leaks an answer key into runtime retrieval and must be removed; the verification audit is designed to catch it.

## Edge cases, failure conditions and escalation

- A DOMD in `sample-data/` that contains "QA scenarios" (Spec §6) must describe rules to test, not expected results (open question OQ-07).
- Fixture CSV names hinting at the answer (for example `bad_rows_3.csv`): avoid in sample data.

## Provenance

Spec §2 (synthetic data foundation), §6 (C10 placement; independent evaluator), §11, §15 T16, changes C1 and C10.

## Related pages

- [QA flow and strategy](qa-flow-and-strategy.md)
- [QA design input boundary](../qa-independence/qa-design-input-boundary.md)
- [Retrieval procedure](../../docs/design/knowledge-base-retrieval.md)
