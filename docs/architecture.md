# Architecture

Data Engineering Automation for Databricks is a local, single-user application that turns a Data Object Mapping Document (DOMD) and its CSV source files into curated Delta tables in Unity Catalog, each one built by a generated Development notebook and checked by an independently generated QA notebook. This page describes the components, how they talk to each other, and the boundaries that keep generated code contained.

## System context

```mermaid
flowchart LR
    user([Data engineer]) -->|DOMD + CSVs, approval, answers, signoff| ui[React UI]
    ui -->|REST + server-sent events| api[FastAPI backend]
    api --> ledger[(SQLite ledger)]
    api --> store[(Content-addressed artifact store)]
    api --> graph[LangGraph harness]
    graph -->|typed tools only| api
    graph -->|Messages API, streaming, prompt caching| claude[Claude]
    api -->|OAuth M2M as orchestrator| dbx[Databricks workspace]
    watcher[Job watcher] -->|reads job state| dbx
    watcher --> ledger
```

| Component | Technology | Responsibility |
| --- | --- | --- |
| UI | React 19, TypeScript, Vite | Upload, intake review, approval, live progress, clarifications, human decisions, per-object signoff |
| Backend | Python 3.11+, FastAPI, Pydantic | Owns every real action: intake, approval, provisioning, Bronze ingestion, static scan, notebook import, job submission, QA evidence verification, signoff |
| Agent harness | LangGraph 1.3, Anthropic SDK | Runs the planning, Development, QA, repair and reporting roles as bounded tool loops; checkpoints to its own SQLite file |
| Model gateway | Anthropic Messages API | Streams every call, applies prompt caching, enforces the per-request output cap and the per-run budget with a pre-call hold |
| Ledger | SQLite | The source of facts: runs, objects, transitions, artifacts, scans, jobs, observations, model calls, QA evidence, approvals, human decisions |
| Artifact store | Local files addressed by SHA-256 | Immutable notebook revisions, contracts, repair contexts and evidence copies |
| Job watcher | Separate process | Polls Databricks job runs and records observations in the ledger; the graph resumes from those recorded facts |
| Knowledge base | Markdown in [`_ENGINEERING_KB/`](../_ENGINEERING_KB/README.md) | The engineering rules the roles retrieve by keyword, with QA-only pages marked |

## Backend modules

The backend package is [`app/backend/dbxauto/`](../app/backend/dbxauto/).

| Module | Purpose |
| --- | --- |
| `intake.py` | Deterministic DOMD and CSV scan: sheets, objects, sources, gaps. No model calls |
| `contracts.py` | Builds the structured per-object contract (grain, keys, joins, rules) from the DOMD |
| `runs.py` | The run manager: states, approval envelope, caps, scope checks, roll-up |
| `states.py` | Run and object state machines and their legal transitions |
| `harness.py` | The LangGraph graph and the bounded tool loop for each role |
| `prompts.py` | The role prompts sent to Claude (also exported to [`prompts/`](../prompts/README.md)) |
| `tools.py` | The typed tool surface each role may call, with role scopes and strict-compatible schemas |
| `model_gateway.py`, `budget.py` | Model calls, prompt caching, cost estimation, budget reservations |
| `knowledge.py` | Keyword retrieval over the knowledge base, with QA-page filtering |
| `qa_isolation.py` | QA input manifests and the absence check that keeps Development material out of QA context |
| `scanner.py` | Static pre-import gate for generated notebooks |
| `provisioning.py`, `ingestion.py` | Per-run schemas, volumes and grants; Bronze loads |
| `jobs.py`, `watcher.py` | Notebook import, one-time job submission, failure classification, job observation |
| `evidence.py` | QA evidence schema and SHA-256 verification |
| `ledger.py`, `artifacts.py` | Persistence |
| `preflight.py`, `readiness.py`, `envfile.py` | Local configuration, offline readiness and live preflight |
| `api.py` | HTTP endpoints and the event stream |

## Databricks layout per run

Every run gets its own schemas inside the configured catalog, so runs never share tables and a run can be inspected or dropped as a unit. See [per-run schemas](platform/per-run-schemas.md).

```mermaid
flowchart TB
    subgraph catalog["Catalog (DBX_CATALOG)"]
        subgraph bronze["run_&lt;id&gt;_bronze"]
            raw["Raw tables: one per CSV, all columns STRING, plus audit columns"]
            staging["staging volume"]
        end
        subgraph curated["run_&lt;id&gt;_curated"]
            targets["Curated targets: one per DOMD object"]
        end
        subgraph evidence["run_&lt;id&gt;_evidence"]
            qaev["qa_evidence volume: one JSON file per QA run"]
        end
    end
    dev["Development notebook (runs as Development SP)"] -->|read| raw
    dev -->|MERGE / overwrite| targets
    qa["QA notebook (runs as QA SP)"] -->|read| raw
    qa -->|read| targets
    qa -->|write| qaev
```

## Identities and containment

Three service principals separate who can do what. Generated code never runs as the orchestrator.

| Identity | Used by | Can | Cannot |
| --- | --- | --- | --- |
| Orchestrator | Backend only (OAuth M2M) | Create the run's schemas and volumes, load Bronze through the SQL warehouse, import notebooks, grant Can run, submit jobs that run as Development or QA | Run generated code; it is not a workspace admin |
| Development | Run-as for Development jobs | Read the run's Bronze, write the run's curated schema | Write evidence, read other runs |
| QA | Run-as for QA jobs | Read Bronze and curated, write the run's evidence volume | Write any table |

The orchestrator needs the **Service principal: User** role on the Development and QA principals to submit jobs that run as them. Full grants are in [Unity Catalog permissions](platform/unity-catalog-permissions.md) and [service principals](platform/service-principals.md).

Containment is layered:

1. **Run-as identity and Unity Catalog grants** are the real boundary.
2. **Static scan** ([`scanner.py`](../app/backend/dbxauto/scanner.py)) rejects notebooks before import: unknown imports, shell and `%run` magics, network access, secrets, DROP, GRANT, DELETE, writes outside the run's own locations, and calls serverless compute does not support (`.cache()`, `.persist()`, `.rdd`, `sparkContext`).
3. **Revision pinning.** Each notebook is stored by SHA-256, imported under the approved workspace root, exported again and compared, and re-checked right before submission.
4. **Typed tools.** Claude cannot run SQL, shell commands or network requests and never sees credentials. It acts only through the tools in the [tool inventory](tools/tool-inventory.md).

## QA independence

The QA role is designed from the approved contract and the Bronze schema only. It never sees the Development notebook, its prompts or its reasoning. Before every QA model call the harness records a manifest of everything in the context and checks that no Development artifact is in it; a violation stops the object. QA verdicts come from an evidence file whose SHA-256 is checked against the hash the notebook reports, never from model text. See [tools, context and QA isolation](design/tools-context-and-qa-isolation.md) and the [QA independence pages](../_ENGINEERING_KB/qa-independence/qa-design-input-boundary.md) of the knowledge base.

## Failure classification and repair

Job outcomes are classified by code, not by the model, and each class has one response:

| Class | Example | Response |
| --- | --- | --- |
| Infrastructure or permission | Missing grant, run-as refused | Block the object; no repair |
| Scan rejection | Forbidden import | Bounded repair round for that notebook |
| Code exception | Notebook raised an error | Bounded repair round for that notebook |
| QA assertion failure | Duplicate keys in the target | Preserved for a person to decide; never auto-repaired |
| Ambiguity | Grain not stated in the DOMD | Clarification request to the person |
| Scope change | Planning found a different object set | Pause for re-approval |
| Budget or cap | Model budget or job cap reached | Stop the run |

Repairs are isolated by notebook type: Development repair never sees QA code or expected values, and QA repair may fix a crash but may never weaken, remove or re-baseline an assertion. See [state and routing](design/state-and-routing.md) and the [repair policy](../_ENGINEERING_KB/agent-policies/repair-policy.md).

## Further reading

- [Workflow](workflow.md): the stages a run goes through
- [Agent harness design](design/agent-harness.md) and [state and routing](design/state-and-routing.md)
- [Model gateway, budget and security](design/model-gateway-budget-and-security.md)
- [Run ledger and watcher](design/run-ledger-and-watcher.md)
- [Product specification](specification/product-specification-v4.1.md)
