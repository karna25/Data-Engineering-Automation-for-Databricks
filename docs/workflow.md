# Workflow

A run takes one DOMD workbook, its CSV source files and an instruction, and ends with a curated table per in-scope object, hash-verified QA evidence and a per-object signoff decision. Nothing chargeable happens before approval.

```mermaid
flowchart TD
    A[1. Intake] --> B[2. Approval]
    B --> C[3. Planning]
    C -->|scope differs| B
    C --> D[4. Provisioning]
    D --> E[5. Bronze ingestion]
    E --> F[6. Development and QA generation]
    F --> G[7. Static scan]
    G -->|rejected| R[Repair]
    G --> H[8. Development job]
    H -->|code error| R
    H --> I[9. QA job]
    I -->|QA code error| R
    I -->|assertion failed| P[Human decision]
    R --> G
    I --> J[10. Evidence verification]
    J --> K[11. Report]
    K --> L[12. Human signoff]
```

## Stages

| # | Stage | What happens | Cost |
| --- | --- | --- | --- |
| 1 | **Intake** | The backend scans the workbook and CSVs deterministically: sheets, objects found, sources, column coverage and gaps. Ambiguities are listed, not resolved | Free, no model call |
| 2 | **Approval** | The person approves one envelope: object scope, per-run schemas, identities, compute profile and caps (model budget, output tokens per request, job count, job timeout, run time, repair rounds). Live runs also need an explicit live authorization for that run only | Free |
| 3 | **Planning** | Claude reads the per-object contracts and reports the exact object set. A different set, or a new source dependency, pauses the run for re-approval. Missing keys, grains or rules become clarification requests | Model |
| 4 | **Provisioning** | The orchestrator creates `run_<id>_bronze`, `run_<id>_curated` and `run_<id>_evidence`, the staging and evidence volumes, and the per-run grants | SQL warehouse |
| 5 | **Bronze ingestion** | Each CSV becomes one Bronze table with every column as a string, plus audit columns (`_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256`, `_source_row_number`). Inserts are parameterized and identifiers validated | SQL warehouse |
| 6 | **Generation** | Per object, the Development role writes a PySpark notebook that builds the curated target with an idempotent write. The QA role independently writes a read-only notebook that tests the target against the contract and writes a JSON evidence file | Model |
| 7 | **Static scan** | Every notebook revision is scanned before import. A rejection returns its findings to the generating role for a bounded repair | Free |
| 8 | **Development job** | The notebook is imported under the approved workspace root, re-verified, and submitted as a one-time serverless job that runs as the Development principal | Serverless compute |
| 9 | **QA job** | The QA notebook runs as the QA principal after the Development job succeeds | Serverless compute |
| 10 | **Evidence verification** | The backend reads the evidence file from the volume, checks its SHA-256 against the hash the notebook reported, and records pass, fail, error and skipped counts | Free |
| 11 | **Report** | The reporting role writes a short factual summary from recorded facts only: per-object result, job IDs, evidence hashes, repairs and cost | Model |
| 12 | **Signoff** | A person accepts or rejects each object. Business acceptance is never inferred from a passing run | Free |

## Repair loop

- **Scan rejection or code exception:** the generating role gets the findings or the error and makes the smallest change. Each notebook has a fixed number of repair rounds (default two).
- **QA code error** (the QA notebook crashed, or its evidence was missing or inconsistent): QA repair may fix the code but may not weaken or remove an assertion.
- **QA assertion failure:** preserved as a real finding. A person chooses to authorize a Development change, reject the assertion, or clarify the contract. No automatic repair.

## Run and object states

Each object moves through `pending → contract_ready → dev_generated → qa_generated → scanning → dev_running → dev_succeeded → qa_running → qa_passed` with side paths for clarification (`awaiting_clarification`), repair (`scan_rejected`, `dev_failed`, `repairing`, `qa_error`, `qa_repairing`), real QA findings (`qa_failed`, `awaiting_human_decision`) and stops (`blocked`, `skipped`, `cancelled`, `budget_exhausted`). The run rolls up to `success`, `partial_success`, `failed`, `blocked`, `cancelled` or `budget_exhausted` from its objects. Every transition is a ledger row with a reason. See [object states](../_ENGINEERING_KB/agent-policies/object-states.md) and [run states and roll-up](../_ENGINEERING_KB/agent-policies/run-states-and-roll-up.md).

## Example timeline

The first fully successful live run, `r202612115npd`, built two objects in ten minutes:

| Time (UTC) | Event |
| --- | --- |
| 15:56:33 | Intake complete, approval recorded, run started |
| 15:56:37 | Planning resolved both object contracts |
| 15:57:09 | Bronze loaded: four tables, 70 rows |
| 15:58:15 | O01 Development notebook generated and scanned |
| 16:00:36 | O01 QA notebook generated and scanned |
| 16:00:38 | O01 Development job submitted |
| 16:04:19 | O01 Development job succeeded; O02 Development job submitted |
| 16:05:45 | O01 QA passed: 56 of 56 assertions |
| 16:06:35 | O02 QA passed: 63 of 63 assertions; run `success` |

The full account is in the [POC report](report/poc-report.md).
