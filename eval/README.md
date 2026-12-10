# Offline evaluation (`eval/`)

Everything here reveals expected results, so **no runtime role, tool, index or prompt may read this folder**. The application's retrieval and file tools use an allowlist that excludes it.

| Path | Purpose |
| --- | --- |
| `scenarios.json` | Expected handling for each fixture: intake result, object and run states, and what must never happen |
| `reference/` | Independent pure-Python implementation of each fixture's object contracts, written from the DOMD rules |
| `build_expected.py` | Regenerates `expected_outcomes/` from the fixtures |
| `expected_outcomes/<scenario>/<object>.csv` | Expected curated rows (technical columns excluded) |
| `run_evaluation.py` | Compares a curated table export with the expected rows: missing/extra rows and columns, duplicate keys, value mismatches |
| `mutations/mutate.py` | Produces deliberately wrong targets to prove the evaluator catches them |

```bash
python eval/build_expected.py
python eval/run_evaluation.py --scenario flagship --object O02 --actual exports/curated_claim_reconciliation.csv
```
