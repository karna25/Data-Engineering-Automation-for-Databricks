# Fixture validation report

Results of the fixture checks, run offline on 2026-12-10 with Python 3.13 and OpenPyXL 3.1.5. No Databricks, model or network calls were involved.

## What the checks cover

| Check | Where |
| --- | --- |
| Regeneration gives byte-identical CSVs and cell-identical workbooks | `tests/fixtures/test_fixtures.py::test_regeneration_is_identical` |
| Every declared source exists; every mapped column and join/filter column exists in its CSV | `scripts/validate_synthetic_fixtures.py` |
| Source keys are unique and non-blank; money columns parse as exact decimals | `scripts/validate_synthetic_fixtures.py` |
| The alternate `Lookups` sheet equals `visit_types.csv` | `scripts/validate_synthetic_fixtures.py` |
| Each negative and scope case shows exactly the fault it was built for | `scripts/validate_synthetic_fixtures.py` (`CASE_FAULTS`) |
| Expected outputs have exactly one non-blank row per `encounter_id` / `claim_id` | `scripts/validate_synthetic_fixtures.py` |
| Nothing under `sample-data/` contains an expected row or file | `scripts/validate_synthetic_fixtures.py` (leakage check) |
| Hand-computed values (ages around birthdays, trimmed joins, mismatches, line exceptions) | `tests/fixtures/test_evaluator.py::test_hand_checked_flagship_values` |
| The evaluator accepts identical output, catches five kinds of mutation and reports `NOT_RUN` | `tests/fixtures/test_evaluator.py` |

`n06_line_rule_violation` has no structural finding by design: the fault is semantic. It is caught by comparing outputs, because only claim `CLM-00002` changes (`has_line_exception` becomes `Y` while the header still balances).

## Commands and output

The commands that print expected rows or values (`eval/build_expected.py`, and the evaluator run that shows a caught value change) are recorded in [`eval/validation-output.md`](../../eval/validation-output.md), because documentation outside `eval/` must not reveal expected results.

```text
$ python scripts/generate_synthetic_fixtures.py
wrote 13 fixtures under sample-data

$ python scripts/validate_synthetic_fixtures.py
[dataset] flagship: clean
[dataset] alternate: clean
[case] n01_missing_column: missing_mapped_column
[case] n02_duplicate_key: duplicate_key
[case] n03_broken_join_key: condition_column_missing
[case] n04_bad_decimal: bad_decimal
[case] n05_ambiguous_rule: clarification_marker
[case] n06_line_rule_violation: no structural finding
[case] n07_workbook_csv_mismatch: declared_source_missing, undeclared_file
[case] n08_null_key: null_key
[case] s01_one_object: object_count_1
[case] s02_three_objects: object_count_3
[case] s03_no_object_inventory: no_object_inventory
[expected] 11 expected output files, one row per key: yes
[leakage] expected results under sample-data: none
RESULT: PASS

$ python eval/run_evaluation.py --case flagship
O01: NOT_RUN — no candidate
O02: NOT_RUN — no candidate
exit code 3

$ python -m pytest tests/fixtures
30 passed in 1.16s
```
