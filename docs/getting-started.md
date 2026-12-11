# Getting started

## Prerequisites

| Need | Version | Needed for |
| --- | --- | --- |
| Python | 3.11 or newer | Backend and tests |
| Node.js | 22 or newer | UI |
| Anthropic API account | API billing (not a chat subscription) | Agent runs |
| Databricks workspace | Unity Catalog, serverless jobs, a SQL warehouse | Live runs |

Everything except the agent and live runs works offline against the built-in fake workspace.

## Windows: one-step start

Double-click `START_POC.cmd` in the repository folder. On the first run it:

1. creates `.env` from `.env.example` if `.env` is missing;
2. installs missing Python and UI packages;
3. prints the offline readiness check;
4. starts the backend, the UI and, in live mode, the job watcher;
5. opens the app in the browser.

Running it again restarts this application's own processes; another program on the same port is left alone and the next free port is used. Press Ctrl+C in its window to stop.

| Command | What it does |
| --- | --- |
| `START_POC.cmd --setup-secrets` | Asks for the orchestrator secret and the Anthropic API key with hidden input and writes them to `.env` where the value is still a placeholder |
| `START_POC.cmd --check` | Sets up and prints the readiness check without starting anything |
| `START_POC.cmd --preflight` | Read-only, non-billable checks against the real workspace and the Anthropic API, with a fix for every blocker. See [live readiness](operations/live-readiness.md) |

## Any platform: manual start

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev,live]" -c constraints.txt
python -m dbxauto                                       # API on 127.0.0.1:8000, loads the root .env
cd app/frontend && npm ci && npm run dev                # UI on 127.0.0.1:5173, proxies /api to the backend
```

## Your first run (offline)

1. Open the UI and upload `sample-data/flagship/domd.xlsx` with the four CSV files next to it.
2. Review the intake: two objects, **O01 Curated Encounter** and **O02 Curated Claim Reconciliation**.
3. Approve the envelope. Offline, the run stops after approval with a clear status, because no model or workspace is connected.

## Your first live run

1. Set up the three service principals, grants, workspace folder and SQL warehouse described in [live readiness](operations/live-readiness.md) and the [platform design](platform/README.md).
2. Fill the identifiers in `.env` (see [configuration](configuration.md)) and run `START_POC.cmd --setup-secrets`.
3. Run `START_POC.cmd --preflight` until it reports no blockers.
4. Set `DBX_LIVE_ENABLED`, `DBXAUTO_AGENT_PHASE` and `DBXAUTO_PAID_CALLS` to `true` and restart.
5. Upload the flagship bundle, approve the run and tick **I authorize live execution for run ...**.
6. Watch the run in the UI. When it finishes, review the evidence and record a signoff for each object.

## Tests

```bash
python -m pytest                                   # backend, fixtures, evaluator and documentation checks
python tools/kb/verify_kb.py .                     # documentation checks only
cd app/frontend && npm test && npm run build       # UI tests and production build
```
