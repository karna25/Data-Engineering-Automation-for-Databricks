# Service principals

Data Engineering Automation for Databricks uses three OAuth machine-to-machine (M2M) service principals. No personal access tokens are used, and no credential is ever visible to the model, written to a notebook, a prompt, a log or the repository.

| Identity | Config name | Used by | Purpose |
| --- | --- | --- | --- |
| Orchestrator | `DBX_ORCHESTRATOR` | FastAPI backend and job watcher only | Creates per-run schemas and volumes, applies per-run grants, stages files and ingests Bronze, imports notebooks, creates/runs/cancels jobs and sets their run-as identity, reads QA evidence |
| Development | `DBX_DEVELOPMENT` | Run-as identity of Development notebook jobs | Reads the run's Bronze schema, writes the run's curated schema |
| QA | `DBX_QA` | Run-as identity of QA notebook jobs | Reads the run's Bronze and curated schemas, writes only the run's QA evidence volume |

## Rules

1. Generated notebooks never run as the orchestrator. The job-submission service rejects any job whose run-as identity equals the orchestrator's application ID.
2. The backend authenticates as the orchestrator only. It never authenticates as the Development or QA principal; it only names them as a job's run-as identity.
3. Each principal is scoped to catalog `poc_dev`, the approved workspace root (`/Workspace/<approved_root>/runs/`) and the approved compute.
4. Credentials are read from the local environment at backend start-up (`DBX_HOST`, `DBX_ORCHESTRATOR_CLIENT_ID`, `DBX_ORCHESTRATOR_CLIENT_SECRET`, `DBX_DEVELOPMENT_APP_ID`, `DBX_QA_APP_ID`). Only the orchestrator has a secret on the local machine; the other two are referenced by application ID.
5. The local `.env` file is never created, rewritten or committed by tooling. An `.env.example` with placeholder values documents the variable names.
6. Changing any principal's privileges requires a new run approval.

## Open items

- The privilege that lets the orchestrator launch jobs as another service principal (`UNVERIFIED`; expected to be a "service principal user" style role on each run-as principal).
- Whether the workspace allows serverless jobs with a service-principal run-as identity (`UNVERIFIED`).
