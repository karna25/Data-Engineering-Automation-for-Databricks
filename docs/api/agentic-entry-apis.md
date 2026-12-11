# Agentic entry APIs for the UI

These are the backend endpoints the UI uses to drive a run. All of them are served by the single FastAPI app in `app/backend/dbxauto/api.py`, which binds to the loopback address only and allows CORS from the local UI origin only. The generated OpenAPI document (`/openapi.json` on the running backend) is the exact schema; this page explains behaviour, errors and side effects.

## Error format

Every refused request returns `{"detail": {"code": "...", "message": "..."}}`. The UI maps each code to an action.

| HTTP | Code | Meaning |
| --- | --- | --- |
| 400 | `validation`, `invalid_upload` | Bad value, unsafe or duplicate file name, wrong file type |
| 403 | `eval_path_denied` | Any path, query or upload name that points into `eval/` or uses `..` |
| 403 | `permission_denied` | A Databricks privilege is missing (fake or live adapter) |
| 403 | `test_events_disabled` | Test events asked for while not on the fake workspace |
| 404 | `not_found` | Unknown run, object, artifact or clarification, or an artifact from another run |
| 409 | `approval_required` | The step needs an approval, a confirmation or a flag that is missing |
| 409 | `approval_expired` | The approval is older than its time limit (24 hours by default) |
| 409 | `approval_stale` | Caps, identities, catalog, compute profile or uploaded inputs changed since approval |
| 409 | `scope_conflict` | The object list does not match the run's scope |
| 409 | `invalid_state`, `cap_reached` | The run's state does not allow the step, or a run limit was reached |
| 413 | `upload_too_large` | More than 25 MB in one file, 100 MB in all, or 40 source files |
| 422 | `validation` | The request body failed schema validation |
| 429 | `rate_limited` | More than 20 runs created in a minute |
| 500 | `evidence_corrupt` | Stored content no longer matches its recorded hash |
| 501 | `NOT_IMPLEMENTED_AGENT_PHASE` | A harness step called while the agent workflow is switched off |
| 503 | `adapter_unavailable` | Live Databricks is not enabled |

## Endpoints

| Purpose | Method and path | Request | Response | Side effects |
| --- | --- | --- | --- | --- |
| Create run and intake | `POST /api/runs` | Multipart: `instruction`, one `workbook` (.xlsx), any number of `files` (.csv) | `run_id`, `intake`, `run`, `uploads` (name, bytes, SHA-256), `cost` (always zero) | Stores the uploads as immutable artifacts and runs the free intake. No model call and no Databricks call |
| List runs (history) | `GET /api/runs` | | Run summaries, newest first | None |
| Open a run | `GET /api/runs/{run_id}` | | Status, scope, objects with technical state and signoff kept separate, approval, job count | None |
| Intake report | `GET /api/runs/{run_id}/intake` | | The stored intake report | None |
| Confirm N | `POST /api/runs/{run_id}/confirm-objects` | `object_ids` | Updated intake report | Records who confirmed which objects; sets the scope from the count |
| Approve or re-approve | `POST /api/runs/{run_id}/approve` | `acknowledge_caps`, optional `object_ids`, `allow_dev_slice`, `allow_expanded_scope`, `notes` | The approval envelope: version, kind, expiry, objects, budget, caps, compute profile, schemas, three identities, verification levels | Appends an approval version; creates object rows; objects dropped by a re-approval become `skipped`. Run becomes `approved` |
| Start (safe path) | `POST /api/runs/{run_id}/start` | | `status`, `steps` (each with status and provenance), `message` | Re-runs intake, reads adapter configuration, provisions per-run schemas and loads Bronze on the fake workspace only, then sets `awaiting_agent_phase`. Never generates notebooks, submits jobs or calls a model. Repeats nothing already done |
| Adapter status | `GET /api/adapter-status` | | Databricks `MOCK`, `NOT_CONFIGURED` or `UNVERIFIED`; identities and privileges `UNVERIFIED`; Claude `NOT_CONFIGURED` | None; creates nothing |
| Clarifications | `GET /api/runs/{run_id}/objects/{object_id}/clarifications` | | Questions and answers | None |
| Answer a clarification | `POST .../clarifications/{clarification_id}/answer` | `answer` | New clarification artifact and object state | Stores the answer as a new artifact linked to the question |
| Scope re-approval | `POST /api/runs/{run_id}/approve` after a `scope_change` event | `object_ids` equal to the new list | Envelope with `kind: reapproval` and the change it answers | As for approval |
| Test events | `POST /api/runs/{run_id}/test-events` | `kind` (`clarification` or `scope_change`) and its fields | Result of the stand-in event | Raises a clarification or a scope change labelled with provenance `test`. Fake workspace only |
| Events | `GET /api/runs/{run_id}/events?after=&limit=` | | Persisted events in `seq` order | None |
| Event stream | `GET /api/runs/{run_id}/stream` | `after` or the `Last-Event-ID` header | Server-Sent Events: `run_event`, heartbeat comments, `reset`, `end` | None |
| Cancel | `POST /api/runs/{run_id}/cancel` | | `status`, `unconfirmed`, `confirmed`, `databricks_cancel` (what was actually sent) | Stops new submissions; cancels active jobs through the adapter |
| Confirm cancel | `POST /api/runs/{run_id}/cancel/confirm` | | As for cancel | Re-observes jobs; cancels objects once every job is confirmed stopped |
| Human decision | `POST /api/runs/{run_id}/objects/{object_id}/decision` | `decision` (`accept_finding`, `request_development_change`, `clarify_contract`), `notes` | Run summary | Only on `awaiting_human_decision`; recorded in the ledger |
| Signoff | `POST /api/runs/{run_id}/objects/{object_id}/signoff` | `decision` (`pending`, `accepted`, `rejected`), `notes` | Run summary | Records the person's signoff; technical state is unchanged |
| History | `GET /api/runs/{run_id}/history` | | Run and object transitions, approval versions, decisions, signoffs, clarifications | None |
| Artifacts | `GET /api/runs/{run_id}/artifacts` and `GET /api/runs/{run_id}/artifacts/{artifact_id}` | | Metadata (no file paths), then content with an `X-Content-SHA256` header | Content is re-hashed on every read |
| Jobs | `GET /api/runs/{run_id}/jobs` | | Job observations with provenance | None |
| QA evidence | `GET /api/runs/{run_id}/evidence` | | Outcome, `hash_status` (`verified`, `mismatch`, `not_checked`), assertions with expected and observed values, provenance | None |
| Model calls | `GET /api/runs/{run_id}/model-calls` | | The model-call ledger (empty until Claude is connected) | None |

## Event fields

Each event has `seq`, `run_id`, `at` (UTC), `kind`, `object_id`, `payload` (state changes carry `from` and `to`, plus `artifact_id` or `submission_id` where relevant) and `provenance`:

- `local`: computed by the backend.
- `mock`: produced by the fake workspace.
- `live`: observed from Databricks.
- `test`: a labelled test event.

## Changes from the first API version

| Change | What it does |
| --- | --- |
| New endpoints | `start`, `adapter-status`, `decision`, `test-events`, `cancel/confirm`, `history`, `model-calls`, and run-scoped artifact content |
| `approve` | Takes an optional `object_ids`. Leaves the run `approved` (it used to be `running`). Keeps every approval version |
| `provision`, `ingest`, `notebooks`, `run` | Answer `501 NOT_IMPLEMENTED_AGENT_PHASE` until the agent workflow is enabled (`DBXAUTO_AGENT_PHASE=true`) |
| `stream` | Event name is now `run_event`. Adds resume from `Last-Event-ID`, heartbeats, bounded batches and `end` and `reset` events |
| `evidence` | Adds `assertions`, `hash_status` and `provenance` |
| Errors | All errors use the structured `code` and `message` format |
| New run statuses | `approved` and `awaiting_agent_phase` |
