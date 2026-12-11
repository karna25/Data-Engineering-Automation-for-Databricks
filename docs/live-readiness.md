# Live readiness

This page tracks what the live runs in the [Phase 7 plan](phase-7-final-review.md) need. It holds identifiers only and never secrets. Credentials are provided to the backend process by the owner, outside the app; the app never writes `.env`.

## Databricks workspace (provided by the owner, 2026-12-11)

| Item | Value | Status |
| --- | --- | --- |
| Workspace ID | `7474647103381322` | Recorded; not yet contacted |
| Sharing identifier (metastore) | `aws:us-east-2:79a25d3d-3644-4889-bd45-1ab4bb2304d0` | Recorded. It shows the workspace runs on **AWS, us-east-2**. The app does not use Delta Sharing |
| Workspace URL (`DATABRICKS_HOST`) | not provided | **Missing.** It can't be derived from the ID; it looks like `https://<deployment>.cloud.databricks.com` |
| Catalog | `poc_dev` (configured default) | UNVERIFIED in this workspace |

## Still missing before any live run

| Need | How it is provided | Status |
| --- | --- | --- |
| Approval of the live run plan | Decision in the project thread | Waiting |
| Workspace URL | `DATABRICKS_HOST` in the backend's environment | Missing |
| Orchestrator service principal (OAuth M2M) | Client ID in `DBX_ORCHESTRATOR_CLIENT_ID`; client secret in `DATABRICKS_CLIENT_SECRET` in the backend's environment | Missing |
| Development service principal | Application ID in `DBX_DEVELOPMENT_APP_ID`; used only as job run-as | Missing |
| QA service principal | Application ID in `DBX_QA_APP_ID`; used only as job run-as | Missing |
| Unity Catalog grants and run-as permissions | Set up by a workspace admin per the Phase 0.2 permission design; checked by the authorized live permission check | Not set up or verified |
| Compute | Serverless jobs, if enabled in the workspace, or an approved small cluster | Not confirmed |
| Claude API access | See below | Missing |
| Switches | `DBX_LIVE_ENABLED=true`, `DBXAUTO_AGENT_PHASE=true`, `DBXAUTO_PAID_CALLS=true`, set by the owner | Off |

## Claude account

The backend calls Claude through the Anthropic API with the official SDK. That needs an **Anthropic Console** account with API billing (console.anthropic.com), not a claude.ai subscription. A Pro, Max or Team chat plan does not pay for API calls from an application.

Either of these works, on the machine that runs the backend:

- `ant auth login`, a browser sign-in to the Console account that the SDK picks up automatically; or
- an API key from that Console account, in `ANTHROPIC_API_KEY` in the backend's environment.

Model calls are then billed to that Console account. No call is made until paid calls are switched on and a run is approved.
