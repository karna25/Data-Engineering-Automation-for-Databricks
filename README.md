<div align="center">

# Data Engineering Automation for Databricks

**From a mapping workbook and raw CSV files to tested, curated Delta tables, with evidence for every claim.**

![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/typescript-React%2019-3178C6?logo=typescript&logoColor=white)
![Databricks](https://img.shields.io/badge/Databricks-Unity%20Catalog%20%7C%20Serverless-FF3621?logo=databricks&logoColor=white)
![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-1C3C3C)
![Claude](https://img.shields.io/badge/model-Claude-D97757)
![License](https://img.shields.io/badge/license-MIT-green)

[Getting started](docs/getting-started.md) ·
[Architecture](docs/architecture.md) ·
[Workflow](docs/workflow.md) ·
[POC report](docs/report/poc-report.md) ·
[Research paper](paper/README.md) ·
[Presentation](presentation/README.md)

</div>

---

Data engineering teams describe curated datasets in mapping workbooks: which source columns feed which target fields, at what grain, under which rules. Turning those workbooks into production notebooks and tests is slow, repetitive work.

**Data Engineering Automation for Databricks** does that work with an agentic workflow that stays under engineering control. You give it a Data Object Mapping Document (DOMD), the matching CSV files and one instruction. It works out which curated objects the workbook describes, builds each one with a generated PySpark notebook, tests it with an **independently designed** QA notebook, repairs genuine code errors within strict limits, and reports exactly what happened, backed by Databricks job states and hash-verified evidence.

## Results

The first live end-to-end run on Databricks serverless compute built and verified both objects of the flagship dataset in ten minutes, with no repairs.

| Object | QA assertions | Result |
| --- | --- | --- |
| O01 Curated Encounter | 56 / 56 passed | Accepted |
| O02 Curated Claim Reconciliation | 63 / 63 passed | Accepted |

25 model calls, an estimated **$1.59** in model spend, 4 serverless jobs, every write confined to the run's own schemas. Details: [POC report](docs/report/poc-report.md) and [run evidence](evidence/r202612115npd/README.md).

## How it works

```mermaid
flowchart LR
    A[DOMD + CSVs] --> B[Intake]
    B --> C{Approval}
    C --> D[Planning]
    D --> E[Provisioning<br/>+ Bronze load]
    E --> F[Development<br/>notebook]
    E --> G[Independent<br/>QA notebook]
    F --> H[Static scan]
    G --> H
    H --> I[Dev job<br/>as Development SP]
    I --> J[QA job<br/>as QA SP]
    J --> K[Evidence<br/>verification]
    K --> L[Report]
    L --> M{Human<br/>signoff}
    H -. rejected .-> R[Bounded repair]
    I -. code error .-> R
    R -.-> H
```

| Stage | What happens |
| --- | --- |
| **Intake** | Deterministic scan of the workbook and files: objects found, sources, gaps. No model cost |
| **Approval** | One bounded envelope: object scope, identities, schemas, compute and caps on model spend, jobs and time |
| **Planning** | Claude turns the DOMD into a structured contract per object and asks about anything ambiguous |
| **Provisioning and Bronze** | Per-run `bronze`, `curated` and `evidence` schemas; raw CSVs loaded as strings with audit columns |
| **Generation** | A Development notebook writes the curated table; a QA notebook, designed only from the contract, tests it |
| **Scan and run** | Static security scan, then one-time serverless jobs under least-privilege run-as identities |
| **Classify and repair** | Infrastructure, scan, code, QA, ambiguity, scope or budget: each class has its own response |
| **Evidence and report** | Hash-verified QA evidence, job IDs, lineage and cost per object |
| **Signoff** | A person accepts or rejects each object. Acceptance is never inferred from a passing run |

The full stage reference is in [workflow](docs/workflow.md).

## Architecture

```mermaid
flowchart LR
    user([Data engineer]) --> ui[React UI]
    ui --> api[FastAPI backend]
    api --> ledger[(SQLite ledger)]
    api --> graph[LangGraph harness]
    graph -->|typed tools| api
    graph --> claude[Claude]
    api -->|orchestrator SP| dbx[(Databricks<br/>Unity Catalog<br/>serverless jobs)]
    watcher[Job watcher] --> dbx
    watcher --> ledger
```

- **FastAPI** owns every real action. **Claude**, orchestrated by **LangGraph**, acts only through typed tools and never sees credentials.
- A **SQLite ledger** records every fact; status is derived from it, never from model text.
- **Three service principals**: an orchestrator for the backend, a Development identity that can write only the run's curated schema, and a read-only QA identity that can write only the run's evidence volume.

See [architecture](docs/architecture.md) for components, identities, containment and failure handling.

## Design principles

- **Evidence over claims.** Status comes from observed job states and hash-verified QA evidence files.
- **Independent QA.** The QA notebook never sees Development code, prompts or reasoning, and a recorded input manifest proves it.
- **Least privilege at runtime.** Generated code never runs as the orchestrator.
- **No silent fixes.** Real QA failures go to a person. Repairs are bounded, isolated by notebook type, and never weaken an assertion.
- **Ask, don't guess.** Missing keys, grains, joins or rules become clarification requests.
- **Bounded cost.** Nothing chargeable happens before approval; model spend, job count and run time are capped.
- **Human signoff is separate** from technical success.

## Quick start

Windows: double-click `START_POC.cmd`. It creates `.env` from the template, installs dependencies, checks readiness and opens the app.

Any platform:

```bash
python -m pip install -e ".[dev,live]" -c constraints.txt
python -m dbxauto                                   # API on 127.0.0.1:8000
cd app/frontend && npm ci && npm run dev            # UI on 127.0.0.1:5173
```

The app starts in offline mode against a built-in fake workspace, with no model calls. To run live, follow [getting started](docs/getting-started.md#your-first-live-run) and the [configuration reference](docs/configuration.md).

## Repository layout

| Path | Contents |
| --- | --- |
| [`app/backend/`](app/backend/README.md) | FastAPI service, LangGraph harness, model gateway, scanner, Databricks adapter |
| [`app/frontend/`](app/frontend/) | React + TypeScript UI |
| [`prompts/`](prompts/README.md) | The system prompts sent to Claude for each role |
| [`knowledge-base/`](knowledge-base/README.md) | Engineering knowledge base the roles retrieve: DOMD interpretation, data contracts, transformation rules, QA, security, operations |
| [`sample-data/`](sample-data/README.md) | Fictional datasets: flagship, alternate layout, negative and scope cases |
| [`eval/`](eval/README.md) | Offline expected outcomes, reference implementation and evaluator. Never readable at runtime |
| [`docs/`](docs/README.md) | Architecture, workflow, configuration, design, platform, operations, quality and the POC report |
| [`paper/`](paper/README.md) | Research paper (LaTeX source, PDF and the data behind its figures) |
| [`presentation/`](presentation/README.md) | Presentation deck |
| [`evidence/`](evidence/r202612115npd/README.md) | Redacted evidence from the first successful live run |
| [`scripts/`](scripts/), [`tools/`](tools/) | Start-up, fixture generation, documentation checks and prompt export |
| [`tests/`](tests/) | Backend, fixture, evaluator and documentation tests |

## Testing

```bash
python -m pytest                        # backend, fixtures, evaluator, prompts and documentation checks
cd app/frontend && npm test && npm run build
```

## Security

All data in this repository is fictional. Credentials live only in a local, untracked `.env`; workspace identifiers are never committed. See [SECURITY.md](SECURITY.md) to report a vulnerability.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Changes are recorded in [CHANGELOG.md](CHANGELOG.md).

## License

Released under the [MIT License](LICENSE).
