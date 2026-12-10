# DOMD format

The workbook structure the intake service supports. Matching is case-insensitive after trimming, collapsing whitespace and removing punctuation other than `/` and `_`.

## Required sheets

| Role | Accepted sheet names | Required columns (accepted aliases) |
| --- | --- | --- |
| Object inventory | `Objects`, `Object List`, `Object Inventory`, `Object Register` | object ID (`object id`, `obj_id`, `object`), name (`object name`, `name`), target table (`target table`, `target_table`), grain (`grain`, `target grain`) |
| Source inventory | `Sources`, `Source List`, `Source Inventory`, `Source Register` | source ID (`source id`, `source`), file name (`file name`, `file`, `source file`) |
| Mapping | a sheet named in the object inventory's `Mapping Sheet` column, any sheet named `Map_<object id>` or `<object id> Mapping`, or one combined sheet named `Mappings` / `Mapping` | object ID (as above), target field (`target field`, `field`), source table, source field, transformation (`transformation`, `rule text`) |

Optional sheets: `Rules` / `Business Rules`, `Joins`, `Source_Fields` / `Data_Dictionary`, `Relationships`, `Lookups`, `QA_Scenarios`, `Lineage`, `Read_Me`. A lookup sheet's values must also exist in a source CSV, because the curated build reads data only from Bronze.

## Discovery rules

1. The header row is the first row within the first 10 rows whose cells match at least the required columns. Rows above it (banners, notes) are ignored.
2. Grouped two-row headers are supported: when row *h-1* holds merged band labels (`TARGET`, `BRONZE`, `SOURCE`, `TRANSFORMATION`, `JOIN / FILTER`, `TRACE`, in any wording containing those words), each column is qualified by its band, so `Data Type` under `SOURCE SYSTEM` is `source.data_type`.
3. Every mapping row must carry an object ID. A sheet-level binding (`Map_O01` with no object ID column) is accepted only when the object inventory's `Mapping Sheet` column names that sheet; the row-level column wins if both exist.
4. `N` is the number of distinct, non-blank object IDs in the object inventory. If the inventory is missing, unreadable or has blank/duplicate IDs, `N` is `unresolved` and the user confirms the objects.
5. Unrecognized columns are kept and reported, never dropped.
6. Transformation text and conditions are carried verbatim into the object contract; intake does not interpret them.
7. Any cell containing `REQUIRES_HUMAN_CLARIFICATION` is reported as a `clarification_marker` warning with its sheet and row, so planning raises the question instead of guessing.

The flagship fixture uses a single header row and one combined `Mappings` sheet. The alternate fixture uses `Object Register` / `Source Register`, one `<object id> Mapping` sheet per object with grouped two-row headers, and a `Lookups` sheet mirrored by `visit_types.csv`.
