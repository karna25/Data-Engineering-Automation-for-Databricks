# Fixtures

Uploadable, fully fictional input bundles: a DOMD workbook (`domd.xlsx`) plus the CSV source files it declares. Each folder is one upload. Nothing in this folder states or implies an expected result; those live in `eval/`, which runtime tools cannot read.

| Folder | What it is |
| --- | --- |
| `flagship/` | Clinic encounters and claims. Four sources (`patients`, `encounters`, `claims`, `claim_lines`), two objects: O01 Curated Encounter (one row per `encounter_id`), O02 Curated Claim Reconciliation (one row per `claim_id`). Grouped two-row mapping headers, one mapping sheet per object. |
| `alternate/` | Library loans. Three sources (`members`, `items`, `loans`), two objects: O01 Loan Detail, O02 Member Activity. Single-header layout with one combined mapping sheet and different sheet names. |
| `variants/v01_missing_column` | A column declared in a mapping is missing from its CSV |
| `variants/v02_wrong_join_key` | A join condition names a column that does not exist |
| `variants/v03_duplicate_keys` | Repeated business keys with no rule saying which record wins |
| `variants/v04_null_keys` | Blank key and required values |
| `variants/v05_source_grain_trap` | Line-level problems hidden inside plausible header totals |
| `variants/v06_schema_mismatch` | A renamed header and a different date format |
| `variants/v07_boundary_values` | Zero quantities, sub-cent prices, same-day stays |
| `variants/v08_no_object_inventory` | Workbook without an object inventory |
| `variants/v09_three_objects` | Workbook declaring three objects |

The flagship data deliberately includes realistic traps: patient IDs with surrounding spaces, postal codes with leading zeros, soft-deleted patients and encounters, orphan encounters, unrecognized type codes, voided claims and lines, claims without lines, three-decimal unit prices, and header totals that do not match their lines.

Regenerate everything with:

```bash
python tools/fixtures/generate_fixtures.py
python tools/fixtures/validate_fixtures.py
```

Generation is deterministic, so regenerating produces identical CSVs.
