# Offline evaluation (`eval/`)

Everything here reveals expected results, so **no runtime role, tool, index or prompt may read this folder**. The knowledge index and file tools use an allowlist that excludes it.

| Path | Purpose |
| --- | --- |
| `expected_outcomes/case_outcomes.json` | Expected handling of every fixture: intake result, object and run states, and what must never happen |
| `expected_outcomes/<case>/<object>.csv` | Expected curated rows for each case that should produce output (technical columns excluded) |
| `reference/` | Independent pure-Python implementation of the object rules, written from the workbook's Rules sheet, not from the fixture generator |
| `build_expected.py` | Rebuilds the expected rows from the reference implementation |
| `row_purposes.json` | Why each fixture row exists: normal, edge case or trap |
| `run_evaluation.py` | Compares candidate exports with the expected rows |
| `mutations/mutate.py` | Produces deliberately wrong outputs to prove the evaluator catches them |

## Evaluate a run

Export each curated table to `<folder>/<object_id>.csv` (for example `O01.csv`), then:

```bash
python eval/run_evaluation.py --case flagship --candidates exports/
```

For each object the evaluator prints `PASS`, `DIFFERENT` with the missing and extra rows, duplicate keys and value differences, or `NOT_RUN — no candidate` when no export exists. Exit codes: 0 all equal, 1 a difference, 2 usage error, 3 nothing compared.
