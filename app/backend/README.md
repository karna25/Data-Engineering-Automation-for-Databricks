# Backend

The backend is a local FastAPI service that owns every deterministic part of a run: intake, approval, sandbox provisioning, Bronze ingestion, the static notebook scan, job submission, QA evidence checks, cancellation and signoff. AI roles work through it and can never bypass it.

## Run it

```bash
python -m pip install -e ".[dev]"
python -m dbxauto            # serves the API on 127.0.0.1, port 8000
```

On Windows, `START_POC.cmd` at the repository root does all of this and starts the UI too (see the root README). At startup the backend loads the root `.env` (`dbxauto/envfile.py`): it creates `.env` from `.env.example` only when it is missing, lets `.env` values replace stale variables inherited from the shell, treats `<...>` placeholders as unset, and reports key names only, never values. `python -m dbxauto.readiness` and `GET /api/readiness` report the offline configuration status; compute, catalog access and service-principal permissions stay UNVERIFIED until the authorized live permission check.

Interactive API documentation is served at the `/docs` path. By default it uses an **in-memory fake Databricks workspace**: every event it emits is marked `synthetic`, and nothing reaches a real workspace. With `DBX_LIVE_ENABLED=true` the backend uses the live adapter (`dbxauto/databricks/live.py`): SQL on the configured warehouse, volume files, notebook import and one-time serverless jobs, all as the orchestrator. Every live action requires the run's approval to carry an explicit live authorization.

## Modules

| Module | Responsibility |
| --- | --- |
| `config.py` | Settings and caps (job count, ingestion attempts, timeouts, repair rounds, model budget) |
| `envfile.py` | Root `.env`: create from `.env.example` only if missing, load at startup, fill placeholder secrets on request |
| `preflight.py` | Opt-in, read-only live-readiness preflight against Databricks and Anthropic (`START_POC.cmd --preflight`) |
| `readiness.py` | Offline configuration readiness check (`python -m dbxauto.readiness`, `GET /api/readiness`) |
| `ids.py` | Run IDs (`r<YYYYMMDD><4 chars>`) and per-run schema names |
| `ledger.py` | SQLite ledger: runs, objects, transitions, artifacts, scans, jobs, ingestions, model calls, QA evidence, events |
| `intake.py` | Unpaid, deterministic DOMD and CSV inspection that counts the objects in scope |
| `states.py` | Object state machine, run-status roll-up and signoff summary |
| `artifacts.py` | Content-addressed, read-only artifact store with hash checks on every read |
| `provisioning.py` | Per-run schemas, volumes and grants |
| `ingestion.py` | Raw-string Bronze tables with audit columns; overwrite-replace within the attempt cap |
| `scanner.py` | Static notebook scan: imports, calls, SQL, write targets, file writes, magics, secrets, URLs. Fails closed |
| `jobs.py` | Notebook import, idempotent submission under the role's identity, polling, failure classes, cancel, reconcile |
| `evidence.py` | QA summary and evidence-file verification (identity, path, hash, structure, verdict) |
| `budget.py` | Model budget ledger and worst-case pre-call check. Refuses all calls until pricing is configured |
| `contracts.py` | Object-scoped contract retrieval: every DOMD row for one object, verbatim with sheet and row numbers, hashed |
| `knowledge.py` | Role-scoped keyword search over the knowledge base (`eval/` is never indexed) |
| `tools.py` | The typed tool catalog for model roles and its dispatcher; see [tool inventory](../../docs/tools/tool-inventory.md) |
| `runs.py` | `RunManager`: the business workflow that ties the services together |
| `harness.py` | The Claude + LangGraph workflow: a checkpointed run graph and one object graph per object, the bounded tool loop, failure classes, repairs and the run report |
| `model_gateway.py` | Claude calls: approval gate, worst-case budget hold, usage accounting, truncation handling. Paid calls stay off unless `DBXAUTO_PAID_CALLS=true` |
| `qa_isolation.py` | QA input manifest and the check that no Development work reaches a QA request |
| `prompts.py` | Role prompts |
| `watcher.py` | Records job observations only; `python -m dbxauto.watcher` for live use (inert until authorized) |
| `api.py` | HTTP endpoints and a server-sent event stream for the UI |
| `databricks/` | Workspace client protocol, the fake workspace and the guarded live adapter |

## API

| Method and path | Purpose |
| --- | --- |
| `GET /api/health`, `GET /api/config` | Service status, caps, identities and Databricks mode |
| `POST /api/runs` | Upload an instruction, the DOMD workbook and CSV files; runs intake |
| `GET /api/runs`, `GET /api/runs/{id}` | Run summaries |
| `GET /api/runs/{id}/intake` | Intake report |
| `POST /api/runs/{id}/confirm-objects` | Confirm object IDs when intake cannot resolve them |
| `POST /api/runs/{id}/approve` | The single approval that allows chargeable work |
| `POST /api/runs/{id}/provision`, `/ingest` | Create the run's sandbox and load Bronze |
| `POST /api/runs/{id}/objects/{oid}/notebooks` | Store and scan a notebook revision |
| `POST /api/runs/{id}/objects/{oid}/run` | Run an approved revision as the role's identity |
| `POST /api/runs/{id}/objects/{oid}/signoff` | Record a person's business decision |
| `GET /api/runs/{id}/objects/{oid}/contract` | Object contract |
| `GET /api/runs/{id}/objects/{oid}/clarifications`, `POST …/{cid}/answer` | Review and answer clarifications |
| `POST /api/runs/{id}/start` | Start an approved run (the agent workflow when `DBXAUTO_AGENT_PHASE=true`) |
| `POST /api/runs/{id}/objects/{oid}/decision` | A person's decision on a real QA failure |
| `GET /api/runs/{id}/graph` | Where each workflow thread is and what it waits for |
| `GET /api/tools` | Model tool catalog with JSON schemas |
| `POST /api/runs/{id}/cancel` | Cancel active jobs and stop the run |
| `GET /api/runs/{id}/artifacts`, `/jobs`, `/evidence`, `/events` | Run records |
| `GET /api/runs/{id}/stream` | Server-sent events |
| `GET /api/artifacts/{artifact_id}` | Artifact content (hash-checked) |

## Tests

`tests/backend/` exercises the services against the fake workspace: approval gating, grants, Bronze audit columns, re-ingestion and caps, scanner rejections, identity separation, QA tampering and missing evidence, bounded repair, cancellation, restart reconciliation and the HTTP API.
