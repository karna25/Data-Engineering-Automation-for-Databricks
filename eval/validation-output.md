# Validation output (offline only)

Full output of the fixture checks on 2026-12-10, including commands that print expected results. The `exports/` folder held a copy of the expected flagship O02 rows with one value changed (CLM-00004 `billed_amount_total` 845.75 → 845.25).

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

$ python eval/build_expected.py
flagship/O01: 18 rows
flagship/O02: 14 rows
alternate/O01: 9 rows
alternate/O02: 7 rows
n02_duplicate_key/O02: 14 rows
n04_bad_decimal/O01: 18 rows
n05_ambiguous_rule/O01: 18 rows
n06_line_rule_violation/O01: 18 rows
n06_line_rule_violation/O02: 14 rows
n08_null_key/O01: 18 rows
s01_one_object/O01: 18 rows

$ python eval/run_evaluation.py --case flagship
O01: NOT_RUN — no candidate
O02: NOT_RUN — no candidate
exit code 3

$ python eval/run_evaluation.py --case flagship --candidates exports   # O02 with one changed value
O01: NOT_RUN — no candidate
O02: DIFFERENT
{
  "expected_rows": 14,
  "actual_rows": 14,
  "missing_columns": [],
  "extra_columns": [],
  "duplicate_keys": [],
  "duplicate_key_count": 0,
  "missing_rows": [],
  "missing_row_count": 0,
  "extra_rows": [],
  "extra_row_count": 0,
  "value_mismatch_count": 1,
  "value_mismatches": [
    {
      "key": [
        "CLM-00004"
      ],
      "column": "billed_amount_total",
      "expected": "845.75",
      "actual": "845.25"
    }
  ],
  "equal": false
}
exit code 1

$ python -m pytest tests/fixtures
30 passed in 1.16s
```
