# Evidence: live run r202612115npd (2026-12-11)

Run status: **success**. Claude spend for this run: $1.59 (25 model calls).

## Databricks job runs

| Object | Notebook | Databricks run ID | Result | Notebook SHA-256 |
|---|---|---|---|---|
| O01 | development | 641041960293513 | SUCCESS | `ed0937ebd4658eb0386889aa2b370d6ecea20155552c10369a84eade1933c576` |
| O02 | development | 1000235577326988 | SUCCESS | `47bd2e14089de524018d0764cbf0239654ddae895d2ab4156073357a2b8b3e45` |
| O01 | qa | 377636934710612 | SUCCESS | `3ab8bd6cb0e0dfecb5fa1d29f6c2af4dce4ce48917565158ee50e2115118277a` |
| O02 | qa | 366148186557286 | SUCCESS | `7f90eda509d22463e40c289e51395fe1e669b4efb9856b85f9847028c5163e08` |

## Tables

| Table | Rows | Source of count |
|---|---|---|
| poc_dev.run_r202612115npd_curated.curated_encounter | 18 | QA job O01 (assertion O01-A16) |
| poc_dev.run_r202612115npd_curated.curated_claim_reconciliation | 14 | QA job O02 (assertion O02-A01) |
| poc_dev.run_r202612115npd_bronze.encounters | 20 | direct COUNT(*) by orchestrator, 2026-12-11 |
| poc_dev.run_r202612115npd_bronze.patients | 12 | direct COUNT(*) by orchestrator, 2026-12-11 |
| poc_dev.run_r202612115npd_bronze.claims | 15 | direct COUNT(*) by orchestrator, 2026-12-11 |
| poc_dev.run_r202612115npd_bronze.claim_lines | 23 | direct COUNT(*) by orchestrator, 2026-12-11 |

Curated counts come from the QA principal's assertions at test time. The orchestrator is deliberately not granted SELECT on curated tables, so it cannot recount them directly.

## QA reports

| Object | Verdict | Assertions (pass/fail/error/skipped) | Evidence SHA-256 (claimed = recomputed) |
|---|---|---|---|
| O01 | pass (qa_passed) | 56/0/0/0 | `a4386c24d942a5919a11405e741c58e5d4585f9a13fecef9f926abdec0357349` (match) |
| O02 | pass (qa_passed) | 63/0/0/0 | `7d5ccc6ec667e60180bbab7fa7f57b54de82b6b35dab6b389a1984870865db24` (match) |

Evidence files were downloaded again on 2026-12-11 and re-hashed; both match the hash the QA job reported.

## Files

- `notebooks/`: the four generated notebooks (SHA-256 matches the app record)
- `qa_reports/`: per object, the full evidence file (every assertion) and a summary with hashes
- `run_report/`: the final application run report

  - `O01_development_notebook.py` sha256 `ed0937ebd4658eb0386889aa2b370d6ecea20155552c10369a84eade1933c576`
  - `O01_qa_notebook.py` sha256 `3ab8bd6cb0e0dfecb5fa1d29f6c2af4dce4ce48917565158ee50e2115118277a`
  - `O02_development_notebook.py` sha256 `47bd2e14089de524018d0764cbf0239654ddae895d2ab4156073357a2b8b3e45`
  - `O02_qa_notebook.py` sha256 `7f90eda509d22463e40c289e51395fe1e669b4efb9856b85f9847028c5163e08`
