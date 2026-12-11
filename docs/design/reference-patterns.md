# Reference patterns

Structural patterns observed in real-world mapping workbooks and Databricks notebooks, abstracted so that no names, records, codes or logic from the originals remain. They inform how the knowledge base describes DOMD layouts and notebook behavior. They are design inputs, not templates.

## Mapping workbook patterns

- One mapping sheet per curated object, one row per target field (target-first layout).
- Grouped two-row headers: merged band labels over column labels, in three bands from left to right:
  1. **Target/consumer:** target field name, consumer API object name, consumer API field name, data type, length, required (Y/N), unique (Y/N).
  2. **Bronze landing:** Bronze column name, Bronze table name.
  3. **Source system:** source field name, field label, length, data type, source table, transformation (free text), join/filter condition.
- Transformation text styles: "populate as-is"; a constant literal; concatenation of several fields with a separator after a lookup-based conversion; "refer to tab X" for complex rules.
- `N/A` source cells for derived or constant target fields.
- A separate lookup/rules tab referenced from transformation text, and a "sample mapping" tab with a worked example.
- Data traps: a one-to-many description table that must be filtered (for example by language) to avoid row explosion; source soft-delete flags that must be filtered; keys that must be trimmed before joining; composite business keys made of several target fields.

## Development notebook patterns

- A parameter cell (widgets): source schema, target schema/table, comma-separated key list, debug flag, write-enabled flag, delete-handling flags, filter values, test-mode flag.
- Shared utility notebooks pulled in with `%run`.
- Source read; transformation as SQL/DataFrame code (distinct, trim, left joins, flag/language filters, null fill).
- Technical columns: a key value built from the configured key columns, created/updated timestamps, a deleted flag; then de-duplication on the key.
- Create the target table if missing; `MERGE` into Delta on the key, excluding technical columns from change detection; exit with a structured JSON status.

## QA notebook patterns

- Run flag; test properties (report location, tester, test-case ID); inline synthetic input rows loaded into temp views; inline expected output rows; invoking the target notebook in test mode; asserting an "OK" exit status; expected-versus-actual comparison; HTML report.

## How Data Engineering Automation for Databricks adapts them

| Observed pattern | Decision in this project |
| --- | --- |
| Scala notebooks | **PySpark** only |
| Shared `%run` utility library | Generated notebooks are **self-contained**; `%run` / `dbutils.notebook.run` outside the allowlist is rejected by the static gate |
| Widgets/parameters | Allowed; values come from job parameters set by the backend, never typed secrets |
| Technical key/timestamp/deleted columns | Adopted as **proposed** curated technical columns (for example `_pk`, `_run_id`, `_created_at`, `_updated_at`, `_dev_revision_sha`; a soft-delete column only if the DOMD requires it) |
| Silent `dropDuplicates` on the key | **Anti-pattern.** Duplicate keys need an explicit DOMD winner rule or `REQUIRES_HUMAN_CLARIFICATION` |
| Blanket null fill | **Anti-pattern** unless the DOMD states the default per column |
| QA injects test data and runs the target notebook | **Not adopted.** QA is read-only and checks the real curated output; injected-input testing uses alternate fixtures and the offline evaluator |
| HTML test report | JSON evidence file (optional HTML rendering) in the run's evidence volume, plus an exit-value summary |
| `MERGE` on a configured key | Adopted; the key comes from the approved object contract |

Additional rule adopted with these patterns: **lookup values a transformation needs must come from a source file listed in the source inventory**, not only from a workbook tab, so there is no hidden source dependency (pending design-review approval).
