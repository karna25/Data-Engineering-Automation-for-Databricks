# Live readiness

This page tracks what the live runs in the [Phase 7 plan](phase-7-final-review.md) need. It holds identifiers only and never secrets. Credentials live only in the owner's local, untracked `.env`. The app creates `.env` from `.env.example` only when it is missing, and writes a secret only when the owner types it into `START_POC.cmd --setup-secrets` for a key that is still empty or a placeholder. Run `python -m dbxauto.readiness` (or `START_POC.cmd --check`) for the current offline status.

## Databricks workspace (provided by the owner, 2026-12-11)

| Item | Value | Status |
| --- | --- | --- |
| Workspace ID | `7474647103381322` | Recorded; not yet contacted |
| Sharing identifier (metastore) | given by the owner in the project thread; not stored in these docs | Recorded. It names the cloud and region of the workspace. The app does not use Delta Sharing |
| Workspace URL (`DBX_HOST`) | set in `.env.example` (not repeated here) | Recorded; not yet contacted |
| Catalog | `poc_dev` (configured default) | UNVERIFIED in this workspace |

## Still missing before any live run

| Need | How it is provided | Status |
| --- | --- | --- |
| Approval of the live run plan | Decision in the project thread | Waiting |
| Orchestrator service principal (OAuth M2M) | Client ID `f21a740c-adb4-49f7-b827-a7ae179805d0` in `DBX_ORCHESTRATOR_CLIENT_ID` (recorded); client secret in `DBX_ORCHESTRATOR_CLIENT_SECRET` in the local `.env` | Secret to be set in the owner's local `.env`; permissions UNVERIFIED |
| Development service principal | `58458b83-14a6-46f9-8291-b45620a2f3a3` in `DBX_DEVELOPMENT_APP_ID`; used only as job run-as | Recorded; permissions UNVERIFIED |
| QA service principal | `7016f102-6330-40b1-a2ba-58dd2def6886` in `DBX_QA_APP_ID`; used only as job run-as | Recorded; permissions UNVERIFIED |
| Workspace folder | `/Workspace/Shared/databricks_automation/runs` in `DBX_WORKSPACE_ROOT` | Recorded; not yet created or verified |
| Unity Catalog grants and run-as permissions | Set up by a workspace admin per the Phase 0.2 permission design; checked by the authorized live permission check | Not set up or verified |
| Compute | Serverless jobs for notebooks; confirmed only by the first approved run | Not confirmed |
| SQL warehouse | `DBX_WAREHOUSE_ID`: a small serverless SQL warehouse with auto stop; the orchestrator needs Can use. Used for per-run schemas, grants and Bronze loads | Not set |
| Claude API access | See below; model `claude-opus-5-5` in `DBXAUTO_MODEL_ID` | Credentials to be set on the owner's machine; model availability UNVERIFIED |
| Switches | `DBX_LIVE_ENABLED=true`, `DBXAUTO_AGENT_PHASE=true`, `DBXAUTO_PAID_CALLS=true`, set by the owner in `.env` | Off |

## Claude account

The backend calls Claude through the Anthropic API with the official SDK. That needs an **Anthropic Console** account with API billing (console.anthropic.com), not a claude.ai subscription. A Pro, Max or Team chat plan does not pay for API calls from an application.

Either of these works, on the machine that runs the backend:

- `ant auth login`, a browser sign-in to the Console account that the SDK picks up automatically; or
- an API key from that Console account, in `ANTHROPIC_API_KEY` in the local `.env`.

Model calls are then billed to that Console account. No call is made until paid calls are switched on and a run is approved.


## Preflight (`START_POC.cmd --preflight`)

The preflight is opt-in and runs on the owner's machine with the local `.env`. It makes read-only, non-billable calls only, and prints a fix for every blocker. It never creates a job, cluster, schema, folder or grant, never sends a Claude message, and never prints a secret (error text is scrubbed). A JSON report is saved under `local_runs/preflight/`. Passing it does not switch on live runs or paid calls.

| Area | What it checks | Call used |
| --- | --- | --- |
| Databricks authentication | OAuth M2M sign-in as the orchestrator; the identity is the orchestrator; not a workspace admin; workspace ID matches `DBX_WORKSPACE_ID` | current user, workspace ID |
| Service principals | Development and QA exist and are active in the workspace | service-principal lookup |
| Job run-as | The orchestrator holds the "Service principal: User" role on Development and QA (needs `DBX_ACCOUNT_ID`; otherwise UNVERIFIED) | rule-set read |
| Unity Catalog | Catalog exists; standing grants from the [permission design](platform/unity-catalog-permissions.md); Development and QA hold nothing broader on the catalog | catalog lookup, effective grants |
| Workspace folder | The run folder exists and the orchestrator has Can manage | folder status and permissions |
| Compute | Profile is `serverless_jobs`; serverless indicator from warehouse listing. Serverless jobs with a service-principal run-as stay UNVERIFIED until the first approved run | warehouse listing |
| Claude | Credentials accepted, the exact model ID exists for the account, the request output cap fits the model | model lookup (not billed) |
| Budget | The configured per-run model budget covers a realistic two-object run at the request cap, from the local price table | offline |

Items it cannot read are MANUAL: the Anthropic credit balance and spend limit, and the current prices.

## First live run

Nothing live happens until a specific run is approved with the live authorization. The flow is: start the app with `START_POC.cmd`, upload the flagship DOMD and four CSVs, approve the run and tick **I authorize live execution for run ...**. The app then plans with Claude, creates the run's schemas and volumes, loads Bronze on the SQL warehouse, generates and scans four notebooks, imports them under the run folder, and submits them as one-time serverless jobs: Development notebooks run as the Development principal and QA notebooks as the QA principal. The watcher process started by `START_POC.cmd` records job states.

Safeguards that stay in force in live mode:

- The approval envelope records the live authorization for that run only; provisioning, Bronze loads, notebook import, job submission and every paid Claude call check it first.
- The backend acts only as the orchestrator. Generated notebooks never run as the orchestrator.
- Each run-as principal is granted Can run on its own notebook only, and the workspace copy is re-checked against the approved revision right before each submission.
- QA generation stays isolated from Development code (QA manifest and absence check), and the configured per-run model budget, the per-request output cap and the job caps apply as before.

The workspace export check compares notebooks line by line, ignoring only blank lines and line endings, because Databricks normalizes them on export (UNVERIFIED until Run 0). Whether Can run on the notebook is enough for a service-principal run-as on serverless is also confirmed by Run 0.
