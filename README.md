# Databricks Automation

**An agentic data-engineering assistant that turns a mapping workbook and raw source files into tested, curated Delta tables in Databricks.**

You give it a Data Object Mapping Document (DOMD), the matching CSV source files and one instruction. It works out which curated objects the workbook describes, builds each one with a PySpark notebook, checks it with an independently designed QA notebook, repairs genuine code errors within strict limits, and reports exactly what happened, with evidence for every claim.

It runs locally for a single user and uses only synthetic data.

## How it works

```
 DOMD workbook + CSV files + instruction
                │
                ▼
 1. Intake            Deterministic scan, no AI cost: files, sheets, objects found (N), gaps
                │
                ▼
 2. Approval          You approve one bounded envelope: object scope, identities,
                       budget per run, compute and job limits
                │
                ▼
 3. Planning          Claude turns the DOMD into a structured contract per object
                      (grain, keys, joins, rules) and asks you about anything ambiguous
                │
                ▼
 4. Sandbox setup     Per-run schemas in Databricks: run_<id>_bronze, _curated, _evidence
                      Raw CSVs ingested to Bronze as strings, with audit columns
                │
                ▼
 5. Build and test    Per object: a Development notebook (writes the curated table) and
                      an independently designed QA notebook (read-only, writes evidence)
                      → static security scan → run under least-privilege identities
                │
                ▼
 6. Classify          Infrastructure, scan rejection, code error, real QA failure,
                      ambiguity, scope change or budget limit, each with its own response
                │
                ▼
 7. Report            Per-object execution, QA and human-signoff status, with job IDs,
                      hash-verified QA evidence, lineage and cost
```

The workflow is orchestrated by **LangGraph** around **Claude**, which acts only through typed backend tools. A **FastAPI** backend owns every real action, a **SQLite** ledger records the facts, and a **React + TypeScript** UI shows live progress.

## Design principles

- **Evidence over claims.** Status comes from observed Databricks job states and hash-verified QA evidence files, never from model text. A job that runs is a technical signal, not proof of business correctness.
- **Independent QA.** The QA notebook is designed from the approved contract and schemas only. It never sees Development code, prompts or reasoning, and a stored input manifest proves it.
- **Least privilege at runtime.** Three service principals: an orchestrator used only by the backend, a Development identity that can write only the run's curated schema, and a read-only QA identity that can write only the run's evidence volume. Generated code never runs as the orchestrator.
- **No silent fixes.** Real QA failures are preserved for human review. Repairs are bounded, targeted and isolated by notebook type, and never weaken an assertion.
- **Ask, don't guess.** Missing keys, grains, joins or rules become clarification requests, not invented logic.
- **Bounded cost.** Nothing chargeable happens before your approval. Model spend, job count and run time each have a cap.
- **Human signoff is separate.** Business acceptance is recorded per object by a person and is never inferred from a passing run.

## Repository layout

| Path | Contents |
| --- | --- |
| [`_ENGINEERING_KB/`](_ENGINEERING_KB/README.md) | The engineering knowledge base: the rules the system and its reviewers follow, in nine areas from DOMD interpretation to run states |
| [`_FIXTURES/`](_FIXTURES/README.md) | Fictional upload bundles: the flagship clinic dataset, an alternate dataset with a different workbook layout, eight negative cases and three scope cases |
| [`eval/`](eval/README.md) | Offline expected outcomes, reference implementation, evaluator and mutation tools. Never readable at runtime |
| [`docs/platform/`](docs/platform/README.md) | Databricks design: service principals, Unity Catalog permissions, per-run schemas, readiness checklist, DOMD format |
| [`app/backend/`](app/backend/README.md) | FastAPI service: intake, approval, sandbox, ingestion, notebook scan, jobs, QA evidence, signoff. Runs against a fake workspace by default |
| [`app/frontend/`](app/frontend/) | React + TypeScript UI, connected to the backend. A labelled in-browser mock remains for interface review |
| [`scripts/`](scripts/) | Fixture generation and validation, and the UI mock catalog |
| [`tools/`](tools/) | Knowledge-base checks |
| [`tests/`](tests/) | Automated tests |
| [`docs/specification/`](docs/specification/product-specification-v4.1.md) | The product specification (v4.1), the source of every policy in the knowledge base |
| [`docs/tools/tool-inventory.md`](docs/tools/tool-inventory.md) | The typed tools model roles may call, their side effects and role scopes, and what stays out of reach |
| [`docs/reference-patterns.md`](docs/reference-patterns.md) | Abstracted mapping-workbook and notebook patterns, and how this project adapts them |
| [`docs/knowledge-base-retrieval.md`](docs/knowledge-base-retrieval.md) | Which knowledge each role may retrieve, and how |
| [`docs/knowledge-base-coverage.md`](docs/knowledge-base-coverage.md) | Requirement traceability, open questions, risks and decisions |
| [`docs/kb-verification-report.md`](docs/kb-verification-report.md) | Automated documentation checks and their latest results |
| [`docs/roadmap.md`](docs/roadmap.md) | Delivery milestones and what each one adds |

## Where to start

1. Read **How it works** above.
2. Open the [knowledge base](_ENGINEERING_KB/README.md) and skim the [glossary](_ENGINEERING_KB/glossary/data-and-domd-terms.md).
3. For the security model, read [containment](_ENGINEERING_KB/notebook-security/containment-model.md) and [service principals](_ENGINEERING_KB/notebook-security/service-principals-and-grants.md).
4. For how results are judged, read [the QA flow](_ENGINEERING_KB/quality-and-testing/qa-flow-and-strategy.md) and [run states](_ENGINEERING_KB/agent-policies/run-states-and-roll-up.md).

## Start it (Windows)

Double-click `START_POC.cmd` in the project folder. On the first run it creates `.env` from `.env.example` (only if `.env` is missing; an existing `.env` is never overwritten), installs missing Python and frontend packages, prints an offline readiness check, starts the backend and the UI, and opens the app in the browser. Running it again restarts this POC's own backend and UI; any other application on those ports is left alone and the next free port is used. Press Ctrl+C in its window to stop both.

- `START_POC.cmd --setup-secrets` asks for the Databricks orchestrator secret and the Anthropic API key with hidden input and saves them to `.env`, only where the value is still empty or a placeholder.
- `START_POC.cmd --check` sets up and prints the readiness check without starting anything.
- `START_POC.cmd --preflight` runs the live-readiness preflight: read-only, non-billable checks against the real workspace and the Anthropic API, with a specific fix for every blocker. See [live readiness](docs/live-readiness.md).
- Live Databricks and paid Claude calls stay off until `DBX_LIVE_ENABLED`, `DBXAUTO_AGENT_PHASE` and `DBXAUTO_PAID_CALLS` are switched on in `.env` after explicit authorization.

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
python -m dbxauto        # local API on 127.0.0.1, port 8000 (loads the root .env)
python -m dbxauto.readiness   # offline configuration check; never prints secrets
cd app/frontend && npm install && npm run dev   # UI on 127.0.0.1, port 5173; proxies /api to the backend
```

## Status

The knowledge base, synthetic fixtures, offline evaluator, platform design, backend services, the typed tool surface and the UI connected to the backend are complete. The backend runs against a fake Databricks workspace until live checks are authorized. The agent workflow follows; see the [roadmap](docs/roadmap.md).

## Security and data

- All data is fictional. Never commit real client or company data.
- Secrets live in local, untracked configuration. `.env`, credential files, local databases and run data are excluded by [`.gitignore`](.gitignore).
- Offline evaluation answer keys will live in `eval/`, which runtime tools and retrieval must never read.
