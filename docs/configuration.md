# Configuration

All settings come from the process environment. At startup the backend loads the repository's root `.env` into it; `START_POC.cmd` creates that file from [`.env.example`](../.env.example) when it is missing and never overwrites an existing one. Values in angle brackets are placeholders and count as unset. `.env` is excluded by `.gitignore` and must never be committed.

Run `python -m dbxauto.readiness` for an offline check of the current values. It never prints a secret.

## Databricks

| Variable | Required for | Default | Description |
| --- | --- | --- | --- |
| `DBX_HOST` | Live | none | Workspace URL |
| `DBX_ORCHESTRATOR_CLIENT_ID` | Live | none | Application ID of the orchestrator service principal (OAuth M2M) |
| `DBX_ORCHESTRATOR_CLIENT_SECRET` | Live | none | **Secret.** OAuth secret of the orchestrator. `START_POC.cmd --setup-secrets` asks for it without echoing |
| `DBX_DEVELOPMENT_APP_ID` | Live | none | Application ID of the Development run-as principal. It has no secret |
| `DBX_QA_APP_ID` | Live | none | Application ID of the QA run-as principal. It has no secret |
| `DBX_CATALOG` | All | `poc_dev` | Unity Catalog catalog that holds the per-run schemas |
| `DBX_WORKSPACE_ROOT` | Live | `/Workspace/Shared/databricks_automation/runs` | Folder under which run notebooks are imported. The orchestrator needs Can manage |
| `DBX_WAREHOUSE_ID` | Live | none | SQL warehouse for provisioning DDL and Bronze loads. The orchestrator needs Can use |
| `DBX_COMPUTE_PROFILE` | Live | `serverless_jobs` | Compute for notebook jobs |
| `DBX_WORKSPACE_ID` | Preflight | none | Lets the preflight confirm that `DBX_HOST` is the intended workspace |
| `DBX_ACCOUNT_ID` | Preflight | none | Lets the preflight read the run-as roles on the Development and QA principals |
| `DBX_LIVE_ENABLED` | Live | `false` | Switches from the built-in fake workspace to the real one |

## Claude

| Variable | Required for | Default | Description |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | Paid calls | none | **Secret.** Anthropic API key. An `ant auth login` profile can be used instead |
| `DBXAUTO_MODEL_ID` | Paid calls | `claude-opus-5-5` | Model used by every role |
| `DBXAUTO_MODEL_EFFORT` | Paid calls | `medium` | Effort setting sent with each request |
| `DBXAUTO_PAID_CALLS` | Paid calls | `false` | Allows billed model calls |
| `DBXAUTO_AGENT_PHASE` | Agent workflow | `false` | Connects the planning, generation and job stages. Without it a run stops after approval |

## Local

| Variable | Default | Description |
| --- | --- | --- |
| `DBXAUTO_BACKEND_PORT` | `8000` | Backend port used by `START_POC.cmd` |
| `DBXAUTO_FRONTEND_PORT` | `5173` | UI port used by `START_POC.cmd` |
| `DBXAUTO_DATA_DIR` | `local_runs` | Ledger, checkpoints, artifacts and uploads |
| `DBXAUTO_APPROVAL_TTL_HOURS` | `24` | How long an approval stays valid |
| `DBXAUTO_TEST_EVENTS` | `true` | Labelled test events for exercising the UI; honoured only with the fake workspace |

## Per-run caps

Caps are proposed in every approval and recorded in the approval envelope. The defaults live in `Caps` in [`config.py`](../app/backend/dbxauto/config.py).

| Cap | Default |
| --- | --- |
| Model budget per run | Configuration value `Caps.model_budget_usd` |
| Output tokens per request | 32,000 (lowered automatically to fit the remaining budget) |
| Notebook jobs per run | 14 |
| Bronze ingestion attempts | 2 |
| Job timeout | 20 minutes |
| Run elapsed time | 90 minutes |
| Repair rounds per notebook | 2 |
| Tool-loop turns per role | 20 |

## Modes

| Mode | Switches | Behaviour |
| --- | --- | --- |
| Offline (default) | all `false` | Fake Databricks workspace, no model calls. Intake, approval and the UI work; runs stop after approval |
| Agent, offline workspace | `DBXAUTO_AGENT_PHASE`, `DBXAUTO_PAID_CALLS` | Real Claude calls against the fake workspace |
| Live | all three `true` | Real Claude and real Databricks. Each run also needs the live authorization box ticked at approval |
