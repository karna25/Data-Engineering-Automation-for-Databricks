# Fixtures

Uploadable, fully fictional input bundles. Each folder holds one DOMD workbook (`domd.xlsx`) and the CSV source files it declares, exactly as a user would upload them. Nothing here states an expected result; those live in `eval/`, which runtime tools cannot read.

All people, facilities, payers, codes and values are invented and safe to show in a demo.

## Datasets

| Folder | Sources | Workbook layout |
| --- | --- | --- |
| `flagship/` | `patients` (12 rows), `encounters` (20), `claims` (15), `claim_lines` (23) | Single header row. Sheets: `Read_Me`, `Objects`, `Sources`, `Source_Fields`, one `Mappings` sheet for both objects, `Joins`, `Rules` (with the grain each rule is checked at), `QA_Scenarios`, `Lineage` |
| `alternate/` | `members` (7), `visits` (10), `visit_types` (4, lookup), `claim_headers` (8), `claim_details` (10) | `Object Register`, `Source Register`, one `O01 Mapping` / `O02 Mapping` sheet per object with grouped two-row headers (TARGET, BRONZE, SOURCE, TRANSFORMATION, JOIN / FILTER), `Lookups`, `Business Rules`, `QA Scenarios` |

Both datasets describe the same two curated objects:

- **O01 Curated Encounter**, one row per encounter, built from visits/encounters and patients/members.
- **O02 Curated Claim Reconciliation**, one row per claim, built from claim headers and claim lines, with billed and paid amounts reconciled and a line-level rule checked before aggregation.

The data is deliberately realistic: IDs with leading zeros, prefixes and hyphenated suffixes; keys with stray spaces; soft-deleted rows; optional relationships; a one-to-many claim-to-line fan-out; free text with commas, quotes and units; a thousands separator in a header amount; three-decimal unit prices; a derived key, a constant column and a lookup-based value. Every rule, join, filter and default is written in the workbook.

## Negative cases (`negative/`)

Copies of the flagship with one change each.

| Case | What was changed |
| --- | --- |
| `n01_missing_column` | `claim_lines.csv` has no `paid_amount` column |
| `n02_duplicate_key` | `encounters.csv` repeats `ENC-0002` with different values |
| `n03_broken_join_key` | The patient join condition names `encounters.pat_id`, which does not exist |
| `n04_bad_decimal` | One `billed_amount` is `1O0.00` (letter O) |
| `n05_ambiguous_rule` | Rule O02-R01 is marked `REQUIRES_HUMAN_CLARIFICATION` for resubmitted claims |
| `n06_line_rule_violation` | One claim line's amount no longer equals quantity × unit price, while the claim header still agrees with it |
| `n07_workbook_csv_mismatch` | The workbook declares `claim_lines.csv`; the upload contains `claim_line.csv` |
| `n08_null_key` | One claim header has a blank `claim_id` |

## Scope cases (`scope_cases/`)

| Case | What was changed |
| --- | --- |
| `s01_one_object` | The object inventory lists only O01 |
| `s02_three_objects` | The object inventory adds O03 |
| `s03_no_object_inventory` | The workbook has no object inventory sheet |

## Regenerate and validate

```bash
python scripts/generate_synthetic_fixtures.py
python scripts/validate_synthetic_fixtures.py
```

Generation is deterministic. CSVs are byte-identical on every run; workbooks are identical cell for cell (`.xlsx` files embed a save time, so their bytes differ). [`fixture_manifest.json`](fixture_manifest.json) lists every file with its hash and row count.
