# DATABRICKS AUTOMATION

## IDEA & PRODUCT BLUEPRINT — Agentic Databricks Engineering POC (Version 4.1)

**Purpose:** Standalone source-of-truth product and architecture document to give Claude **before implementation**.\
**Date:** 7 December 2026\
**Status:** Approved product direction with proposed implementation controls; **not proof of implemented or live-tested features**.\
**Supersedes:** `Databricks_Automation_IDEA_v4.md`. Preserves its goal, development sequence and controls, and resolves the contradictions and gaps found in the v4 review (see the change log).\
**Design inputs:** Original product requirements plus user-provided visual examples of mapping-workbook structure and Databricks Development/QA notebook workflows. Those screenshots are *structural inspiration only*; no proprietary field names, records, business rules, credentials or code may be copied.

---

## v4.1 change log

Every change is marked in the text with **[v4.1·Cn]**, so reviewers can search for `v4.1·`.

| **ID**  | **Change**                                                                                                                                                                                                            | **Sections affected**             |
| ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------- |
| **C1**  | QA notebook patterns made consistent with the read-only QA identity: QA reads real curated output using session temp views only; no test-input tables, no running the Development notebook from QA, no cleanup writes | 4A, 6, 10C, 11                    |
| **C2**  | Added a third identity: the **orchestrator service principal** that provisions, ingests Bronze, imports notebooks and launches jobs. It is never the run-as identity for generated code                               | 4A, 7, 12C, 13, 15 (T11), 17      |
| **C3**  | **Per-run schemas** for Bronze, curated and evidence, so reruns never duplicate data and earlier runs' evidence survives                                                                                              | 4A, 6, 10B, 10F, 15 (T17), 16, 17 |
| **C4**  | Defined the **QA evidence channel**: a bounded JSON summary in the notebook exit value plus a detailed evidence file in a per-run evidence volume, the only place QA can write                                        | 4A, 10C, 11                       |
| **C5**  | Completed the **state model**: QA generation and security-scan states, a QA-notebook repair loop, non-terminal waiting run states, `cancellation_pending`, and run-status roll-up rules                               | 10E, 10F                          |
| **C6**  | Set a **minimum supported DOMD structure** so free intake can count objects (`N`) deterministically, and a rule for when Claude's object count disagrees with intake                                                  | 3, 10A, 15 (T3/T4), 17            |
| **C7**  | Job-cap accounting: what counts toward the cap; proposed notebook cap raised from 12 to 14 to leave room for infrastructure retries; ingestion counted separately                                                     | 12B, 17                           |
| **C8**  | Pre-call cost check: the worst-case cost of each call must fit the remaining run budget; per-request output limit lowered when it would not                                                                           | 12A                               |
| **C9**  | Stored proof of QA isolation: an immutable **QA input manifest** and rendered request saved before each QA generation call                                                                                            | 9, 10C, 15 (T13)                  |
| **C10** | Where fixtures live: uploadable inputs (good and bad) in `_FIXTURES/`; anything revealing expected results in `eval/`                                                                                                 | 6, 11                             |
| **C11** | Repair isolation: the QA-repair node never sees Development code; the Development-repair node never sees QA code                                                                                                      | 9, 10D                            |
| **C12** | Human signoff recorded **per object**, with a run-level summary                                                                                                                                                       | 10E, 16                           |
| **C13** | Removed the leftover "like reference" wording (the document is self-contained)                                                                                                                                        | 13                                |
| **C14** | Flagship fixture reduced from nine to **four** source tables (`patients`, `encounters`, `claims`, `claim_lines`); provider/facility become encounter attributes and payments move to claim lines                      | 6, 15 (T2)                        |

---

## 1. The idea, in plain English

Build a web-based **agentic Databricks engineering assistant** that takes a Data Object Mapping Document (DOMD), the associated synthetic source data, and a user's instruction, then uses **Claude and a controlled collection of tools** to build and test curated data objects in an authorized Databricks sandbox.

The user should **not** have to write individual notebooks, manually upload them into Databricks, create one-off jobs, inspect failures line by line, or run separate scripts for every object. The application should coordinate those activities, record what actually happened, and present a clear result that a data engineer can review.

**North-star workflow**

> Upload DOMD + source files → **deterministic, unpaid intake scan** → review sandbox scope and approve a per-run model + compute budget → Claude interprets scoped contracts → inspect/provision authorized Databricks sandbox (per-run schemas) → deterministically ingest Bronze → generate one PySpark Development and one independently designed QA notebook per object → static pre-import scan → execute with least-privilege Databricks service-principal identities → classify observed results → apply only eligible targeted repairs → report object-level evidence and separate human signoff.

**Approved flagship acceptance scope:** **Two curated objects, O01 and O02**, yielding **four notebooks total** (two Development, two QA). The product parses a variable number of source files, mappings and *curated objects* (`N`), but this POC is formally accepted at **N = 2**. A DOMD with `N ≠ 2` is flagged `outside_poc_scope` and blocked from a normal production-style run; an explicitly approved **single-object development test** at `N = 1` is permitted for the vertical slice. Larger runs require a separate scope/budget authorization and do **not** count as this POC's acceptance. A source table is not a curated object.

This POC is **not a notebook text generator or a simulated workflow monitor**. The distinctive value is the agent's ability to **choose authorized tools, act on real systems, learn from tool observations within a run, and provide inspectable evidence**.

### What the POC must demonstrate

1. **Understanding:** Claude interprets mapping specifications, join relationships, target grain, transformations, and business rules from supplied evidence.
2. **Action:** The agent makes tool calls through typed, restricted backend APIs rather than merely describing steps.
3. **Engineering:** It generates usable, object-specific PySpark Development and QA notebooks.
4. **Execution:** Generated notebooks run in Databricks; the system captures true job IDs, states, outputs, and failures.
5. **Feedback:** The agent uses observed errors to repair only the affected code, subject to limits.
6. **Trust:** The application preserves lineage, decisions, QA findings, costs, and unresolved issues without false PASS claims.

---

## 2. Development strategy: phase-gated, tool-first agentic engineering

Build foundational knowledge, synthetic test data and independently tested business APIs **before** connecting the Claude + LangGraph harness. Do not create a large end-to-end codebase in a single generation step. The purpose of this sequence is to isolate data-contract, tool, UI and model failures early, while every phase ends with inspectable evidence and approval.

| **Development principle**   | **Databricks Automation implementation**                                                                                                                       |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Knowledge foundation        | `_ENGINEERING_KB/` defines terminology, DOMD semantics, QA methods, security boundaries, approval policy and escalation                                        |
| Synthetic data foundation   | `_FIXTURES/` contains internally consistent fake mapping workbooks and CSVs; independent answer keys live under `eval/`, not in the runtime context            |
| Business services first     | FastAPI endpoints validate uploads, discover contracts, inspect/provision the sandbox, ingest Bronze, version artifacts and operate Databricks Jobs            |
| Tool curation               | Classify tool candidates as P1/P2/P3, combine overlaps, label side effects, enforce typed contracts and service authorization                                  |
| Frontend and integration    | React + TypeScript project/run UI; first with clearly labeled mocks, then with working non-AI APIs and real streamed events                                    |
| Agent harness design review | Design a Claude model gateway and **LangGraph** graph, tool routing, checkpoints, object states and bounded error handling before writing model-connected code |
| Agent implementation        | One Claude-centered, tool-using LangGraph system, with separate Planning, Development, independent QA, Repair and Reporting nodes                              |
| Real evaluations            | Start with a one-object vertical slice, then prove a real two-object/four-notebook run and a second two-object fixture                                         |
| Evidence-led improvement    | Prioritize revisions based on actual failing tests, Databricks job traces, budgets and user review; avoid wholesale rewrites                                   |

**Why LangGraph:** Databricks jobs are long-running and the agent must resume after approvals, job completion or cancellation. LangGraph provides explicit transitions and checkpointed workflow position. It does not replace FastAPI, the Python job/run manager, Databricks SDK, or the factual run ledger.

**No external repository required to interpret this document.** Its requirements, workflows, phase gates and acceptance criteria are stated here. Supplemental examples may help the developer, but must never override these requirements.

---

## 3. The user and desired experience

**Primary user:** data engineer or POC reviewer.\
**Secondary user:** architect evaluating agent-driven engineering automation.

### User journey

1. Open **Databricks Automation**; create a project/run.
2. Upload **one DOMD workbook** and **one or more corresponding synthetic source files**; optionally attach rule documents, sample SQL, a data dictionary, or QA expectations.
3. Enter one instruction, e.g.: *"Read the uploaded DOMD and source files, create the curated objects in the approved sandbox, generate and execute Development and QA notebooks, repair recoverable errors, and show the results."*
4. **Before any paid Claude call**, an ordinary Python/OpenPyXL/CSV intake scan inventories files, worksheets, candidate objects (`N`), file integrity, declared columns and obvious missing assets. It labels unresolved meaning as unresolved; it does not pretend to have semantically interpreted the DOMD. **[v4.1·C6]** Object counting relies on the minimum supported DOMD structure (Section 10A). If that structure is missing, `N` is shown as `unresolved` and the user must confirm the object IDs and `N` before approval.
5. The UI shows intake findings, `N = 2` acceptance scope, allowed Databricks identities/paths, Claude **per-run model budget (configured)**, approved compute and job limits. User approval of a run authorizes paid model requests and allowed sandbox work **up to those limits**. Ask again only if a requested limit or approved privilege would be exceeded, **or if the approved object scope changes [v4.1·C6]**; stop safely until approved.
6. The agent uses backend tools to provision/verify resources, ingest actual Bronze data, generate artifacts, import notebooks, execute jobs, and inspect observations.
7. The UI streams **real workflow events** and shows object-level outcomes. An individual failure must not silently stop independent, eligible work.
8. The user reviews notebook revisions, links to Databricks jobs, QA findings, attempted repairs, cost usage, and the final report. Human business-rule acceptance is separately recorded **per object [v4.1·C12]**.

**UX priorities:** one canonical project workspace, a clean React/TypeScript application, live evidence rather than fake animations, dynamic counts of source files/mappings and discovered objects, an explicit POC boundary at `N = 2`, separate technical and human-signoff states, per-run limits, cancellation propagation, and downloadable artifacts. Preserve run history and prior notebook revisions after errors or edits.

**Deployment assumption:** local, single-user POC, served on loopback/localhost; **no login/SSO/authentication UI for the initial demo**. The backend must not be publicly exposed without real authentication, authorization, and transport security. Databricks access still uses dedicated machine identities—local no-auth is *not* a waiver of cloud security.

---

## 4. Product scope and boundaries

### Included in the first POC

- Excel DOMD intake with flexible worksheet interpretation **within the minimum supported structure [v4.1·C6]**; CSV source files initially.
- Source/target metadata extraction, object discovery, dependency identification, and clarification of material ambiguities.
- Real Databricks **sandbox** catalog/schema/volume/table inspection and authorized setup.
- File ingestion into Bronze Delta tables with counts/schema and audit evidence.
- AI-generated PySpark Development notebook per logical target object.
- **Separately reasoned** AI-generated PySpark QA notebook per logical target object.
- Real import, job submission, monitoring, execution result collection, and bounded retries.
- Per-run agent decisions, tools, costs, artifacts, and human review.
- Backend/API tests, agent-harness tests, and live sandbox acceptance scenarios.

### Explicitly out of scope initially

- Unrestricted production access or writes outside the configured sandbox.
- Real client/company datasets or proprietary Confluence materials.
- Enterprise-scale data catalog discovery, arbitrary network/browser tools, autonomous credential management, or arbitrary **agent tool** Python/shell execution. **Generated notebooks themselves execute PySpark code** and therefore require the runtime controls in Section 4A.
- Production SSO, enterprise PostgreSQL, Kubernetes/microservices, generalized visual ETL authoring, or universal DOMD format support.
- Claiming business correctness merely because Python compiles or a Databricks job succeeds.
- A complex swarm of independently deployed agents for appearances; use **LangGraph with one Claude-centered tool-using workflow**.
- Automatic deletion of earlier runs' schemas. Cleanup is a separate, explicit user action and is not an agent tool **[v4.1·C3]**.

### 4A. Mandatory notebook execution containment (non-negotiable)

Generated PySpark is executable code. **Static inspection is defense-in-depth, not a security sandbox**. Access control is enforced by the Databricks *run-as identity* and workspace/compute restrictions:

1. Jobs authenticate using **OAuth machine-to-machine service-principal identities**, not a user's personal access token. Configure these identities and grants before live execution; never hand a model the credentials.
2. **[v4.1·C2] Orchestrator service principal (backend identity):** used only by the FastAPI backend and job watcher, never by the model, and **never the run-as identity of an AI-generated notebook**. It may:
   - `USE CATALOG` and `CREATE SCHEMA` on `poc_dev`, and own the per-run schemas it creates, so it can grant per-run privileges to the Development and QA principals;
   - write the staging volume and Bronze tables via the **deterministic, repository-versioned** ingestion code;
   - import notebooks into the allowlisted workspace folder (for example `/Workspace/<approved_root>/runs/<run_id>/`) and give the Development/QA principals read/run access to them;
   - create, run, monitor and cancel jobs, and set their run-as identity to the Development or QA principal (this needs the Databricks permission that lets one identity launch jobs as another service principal). It has no rights outside `poc_dev` and the approved workspace root.
3. **Development run-as principal:** for each run, `USE SCHEMA` + `SELECT` on that run's Bronze schema, and `USE SCHEMA`, `CREATE TABLE`, `MODIFY` and `SELECT` on that run's curated schema only (see C3, Section 6), plus read/run on its own notebook path. No rights to other runs' schemas, other catalogs or production data.
4. **QA run-as principal:** **read-only** (`USE SCHEMA` + `SELECT`) on the run's Bronze and curated schemas; no `CREATE`, `MODIFY`, `DELETE`, `DROP` or other persistent table-write privileges. Session-local temporary views are permitted. **[v4.1·C4]** Its only write right is `WRITE VOLUME` on that run's **QA evidence volume** (Section 10C), used for QA result files. **[v4.1·C1]** QA therefore cannot create test-input tables, run the Development notebook or perform cleanup writes; QA assertions run against the real curated output and Bronze inputs.
5. Notebook code goes through a **static pre-import gate** for disallowed patterns: `dbutils.secrets`, hard-coded keys/tokens, arbitrary network requests, shell/subprocess execution, unapproved notebook imports (`%run` / `dbutils.notebook.run` outside the allowlist), and SQL `DROP`/`DELETE` or external targets outside the allowlist. Prefer a positive allowlist for destinations and APIs: Development may write only the run's curated schema; QA may write only the run's evidence volume. Fail closed on unparseable/ambiguous code; retain the reason and the rejected revision.
6. **Execution boundary:** restrict compute, network egress, package installation, storage locations and permissions as far as supported by the approved Databricks environment. A text/regex scan alone cannot reliably stop dynamic Python operations.
7. Import and execute **only approved immutable notebook revisions** with matching content hashes; do not execute arbitrary user-supplied shell/SQL snippets as agent tools. Any approved exception must be explicit and logged.

**Perimeter rule:** The POC may safely execute *authorized* generated code **inside a least-privilege Databricks sandbox**. It must never assert that generated Python is intrinsically safe or that a static scan proves security.

---

## 5. Foundational artifact A — Engineering Knowledge Base (build this FIRST)

The first phase creates a detailed Markdown engineering knowledge base that guides Claude's decisions without hardcoding business logic or generating notebooks.

Proposed folder: `_ENGINEERING_KB/` (organizational suggestion, not a locked implementation detail).

| **Category**             | **Required knowledge / documentation**                                                                                                                                                                               |
| ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `domd/`                  | DOMD definitions, **minimum supported structure [v4.1·C6]**, source-to-target mapping semantics, expected worksheet patterns and alternatives, object vs table, transformation notation, ambiguity handling          |
| `data-contracts/`        | Source/target types, keys, target grain, null behavior, join cardinality, dependencies, lineage and source freshness expectations                                                                                    |
| `transformation-rules/`  | Join, filter, aggregation, lookup, deduplication, default, window and change-data semantics; keep examples illustrative                                                                                              |
| `quality-and-testing/`   | Independent QA design, positive/negative scenarios, duplicates, counts, grain checks, boundary cases, financial equations, reconciliation, source-grain vs target-grain assertions, **QA evidence format [v4.1·C4]** |
| `databricks-operations/` | Unity Catalog asset rules, **per-run schema layout [v4.1·C3]**, raw Bronze conventions, no Silver layer, approved compute, idempotent curated targets, monitoring and cancellation                                   |
| `notebook-security/`     | **Orchestrator [v4.1·C2]**, Development and QA identities, UC grants, forbidden code patterns, pre-import checks, read-only QA and egress limitations                                                                |
| `qa-independence/`       | Inputs permitted to QA-design node, excluded Development context, **QA input manifest [v4.1·C9]**, immutable QA expectations, failure classifications and human escalation                                           |
| `agent-policies/`        | Which operations require approval; what to do on ambiguity, scope change, failed jobs, budget exhaustion, invalid permissions, missing evidence, and terminal failures                                               |
| `glossary/`              | Bronze, curated object, grain, mapping, Development notebook, QA notebook, import, execution, evidence, repair, partial success, **orchestrator principal, run schema, evidence volume [v4.1·C2–C4]**                |

Each knowledge item should contain **purpose, definitions, decision criteria, examples, edge cases, failure conditions, and when to ask for human review**. Cite its file and relevant section in agent decisions when practical.

**Source-of-truth hierarchy:** actual uploaded DOMD/source files and explicit user input > project-specific scoped clarifications > general engineering KB examples. Generic KB text **must not override** explicit object mappings or silently invent missing rules. Never ingest E2E answer keys into runtime retrieval.

**Retrieval approach:** parse the DOMD into structured object-level context first. Use direct key-based retrieval for mappings and a simple Markdown search for the engineering KB; introduce RAG with local embeddings/Chroma only if large/unstructured supplemental documents make it useful. Do not add embeddings or vector infrastructure without a demonstrated retrieval need.

---

## 6. Foundational artifact B — Synthetic data + independent expectations (build SECOND)

Create **coherent, realistic-looking, entirely synthetic data** before building the automation harness, with precise expected outcomes kept separate from agent inputs.

**[v4.1·C10] Where things live:**

- `_FIXTURES/` holds only **uploadable inputs**: DOMD workbooks, CSVs, data dictionaries and relationship notes, including the deliberately problematic input variants. Nothing in `_FIXTURES/` may state or imply the expected result.
- `eval/` holds everything that reveals expected results: expected row counts/keys, expected business-rule outcomes, scenario answer keys, mutation scripts and mutated targets, and the evaluator itself.

Prepare `_FIXTURES/` with:

- One complete, **self-consistent DOMD workbook** that follows the minimum supported structure (Section 10A), with source inventory, object definitions, columns, mapping/lineage, joins, transformations, grain, business rules, and QA scenarios.
- Source CSVs whose columns/types actually correspond to the workbook.
- A data dictionary and source relationship notes.
- Both normal and intentionally problematic input variants: missing column, incorrect join key, duplicates, nulls, source-grain validation traps, schema mismatches, boundary values, and a DOMD **without** an object inventory (for T4/C6).

Prepare `eval/` with:

- Carefully designed expected row counts/keys and representative business-rule outcomes for **offline evaluation**, in `eval/expected_outcomes/`, kept **outside the agent's runtime KB/context and tool access** to prevent evaluation leakage.

**Initial flagship demo fixture:** **four** fictional source tables (`patients`, `encounters`, `claims`, `claim_lines`) feeding **two logical curated objects**. Provider and facility details are attribute columns on `encounters`; payment amounts are recorded on `claim_lines`.

- **O01 — Curated Encounter:** intended grain **one row per `encounter_id`**, from `encounters` joined to `patients`, with explicitly defined encounter-level derivations. Assert primary-key uniqueness and source-to-target grain.
- **O02 — Curated Claim Reconciliation:** intended grain **one row per `claim_id`**, from `claims` and `claim_lines`, with explicitly defined line-level billed and paid amounts, reconciliations and permitted exceptions. Validate applicable line-level rules at **source grain before aggregation** as well as claim-level financial totals.

These are **proposed synthetic demo contracts**, finalized and reviewed in Phase 0.2. They are not hard-coded transformation templates and do not dictate the behavior for every future DOMD. Two objects produce **two Development and two QA notebooks**.

Then test a second fixture with a **different number of source files and mappings but still exactly two curated objects**, to prove that the application is not hardcoded to four source tables or one fixed mapping structure.

**Important:** Source tables are **not** equivalent to curated objects. One curated object can use many source tables. Business rules may need to be checked at **source grain before aggregation**; the solution must not defer every rule to a target grain where required columns no longer exist.

**[v4.1·C3] Per-run schema layout:** each run gets its own Unity Catalog schemas, created by the orchestrator principal after approval:

| **Schema / volume**             | **Contents**                                               | **Writer**                             | **Readers**          |
| ------------------------------- | ---------------------------------------------------------- | -------------------------------------- | -------------------- |
| `poc_dev.run_<run_id>_bronze`   | Raw Bronze tables + a staging volume for the uploaded CSVs | Orchestrator (deterministic ingestion) | Development, QA      |
| `poc_dev.run_<run_id>_curated`  | Curated O01/O02 tables                                     | Development principal                  | QA                   |
| `poc_dev.run_<run_id>_evidence` | `qa_evidence` volume holding QA result files               | QA principal                           | Orchestrator/backend |

`<run_id>` is a short, Unity Catalog-safe run identifier. Because every run has its own Bronze and curated schemas, a rerun never appends duplicate Bronze rows to an earlier run's tables, and one run's MERGE or overwrite cannot destroy another run's evidence. Earlier runs' schemas are **kept** until the user explicitly deletes them; retention and cleanup policy is a Phase 0 decision (Section 17).

**Bronze contract:** uploaded CSVs are staged and ingested by **deterministic Python/Databricks ingestion services**, not AI-generated ingestion notebooks, into the run's Bronze schema. Default Bronze fields preserve original CSV values as **strings** (including leading zeros and untrimmed business codes), with technical metadata such as `_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256` and `_source_row_number`. Conversion to typed business columns and validation occur in Development curation according to the DOMD. Reject malformed headers, unsafe paths and unresolvable column collisions; keep input files immutable per run. Re-ingesting within the same run **replaces** that run's Bronze table rather than appending to it.

**Layering:** **Bronze → curated Delta**, **no Silver layer** in this POC. Curated outputs use contract-approved **idempotent `MERGE` or scoped overwrite** based on the target grain and keys, **within the run's curated schema**; repeated Development jobs for the same input/version must not duplicate rows. Deletion/replacement must be limited to explicitly authorized targets; if merge keys are ambiguous, pause for human clarification instead of guessing.

**Independent evaluator:** place offline oracle datasets and evaluation harness in **`eval/`**, outside `app/`, runtime `_ENGINEERING_KB/` and the agent's retrievable context. For example `eval/expected_outcomes/` and eval/run_evaluation.py; the evaluation process can see both a run's curated targets and answer keys, while Claude runtime tools **cannot**. Record expected/actual differences without leaking answer keys into prompt context.

**Visual-pattern inspiration only:** source-to-target worksheets may include source object/field, API label, data type, length, required/unique flags, destination table/field, field transformations and join/filter conditions. **[v4.1·C1]** QA notebooks may use configurable parameters, independently derived expected values, expected-vs-actual comparisons against the **real curated output and Bronze inputs** (using session temp views), JSON/HTML reporting to the evidence volume, and an explicit exit status. Because the QA principal is read-only, QA notebooks **must not** create persistent test-input tables, run the Development notebook, or perform cleanup writes. Tests that need injected synthetic inputs are handled by alternate fixtures (Section 6) and the offline evaluator, not by the QA notebook. These are **design patterns**, not instructions to reproduce any screenshots' actual company mapping, source records or Scala code. Our generated notebooks remain **PySpark**.

**Data privacy:** every synthetic person, organization, record, identifier, diagnosis/code and value must be **clearly fictional** and safe for screenshots. Never import, mimic or reuse private company data.

**Real data platform:** authoritative Bronze and curated data live in **Databricks Unity Catalog / Delta**. Use **local SQLite for factual run metadata/history** and an artifact store for files. **PostgreSQL is not required**.

---

## 7. Architecture — safety perimeter, run manager, LangGraph, Databricks

```
               LOCAL SINGLE-USER REACT + TYPESCRIPT UI
```

`           DOMD / CSVs / instruction / budget & compute approval`

`                                |`

`                                v`

`                   FASTAPI AGENTIC APIS`

`          upload | preview | approve | start | events | cancel`

`                                |`

`                                v`

`          UNPAID DETERMINISTIC INTAKE / SCOPE CHECK`

`     file integrity, sheets, input counts, N-object scope (C6)`

`                                |`

`                       per-run approval`

`                                v`

`          PYTHON RUN MANAGER  <---->  SQLite FACT LEDGER`

`        authorizations; artifact IDs/hashes; job IDs/states;`

`       quotas; identity; event history; per-object outcomes`

`                                |`

`                                v`

`            CLAUDE + LANGGRAPH WORKFLOW`

`       scoped Planning -> Development -> independent QA`

`            -> observe -> classify -> repair or report`

`            graph checkpoint = where workflow is`

`                                |`

`                     restricted typed tools`

`                                v`

`              FASTAPI BUSINESS / TOOL SERVICES`

`        contract retrieval | provisioning | Bronze ingestion`

`         artifact scanning | notebook import | job submit`

`              job polling | cancellation | evidence`

`                                |`

`          Databricks SDK as ORCHESTRATOR principal (C2)`

`                                v`

`                     DATABRICKS SANDBOX (poc_dev)`

`        per-run schemas: run_<id>_bronze | _curated | _evidence (C3)`

`     jobs run as:  Dev principal            QA principal`

`                   read Bronze /            read-only Bronze/curated;`

`                   write run curated        write evidence volume only (C4)`

`                \                    /`

`          workspace notebooks -> approved Databricks Jobs`

`                    Bronze Delta -> curated Delta`

`                                |`

`                   Databricks observed outcomes`

`                                v`

`           per-object evidence / human signoff / reports`

``   Separate OFFLINE `eval/` may read expected outcomes.``

`   Runtime LangGraph nodes and tools may NOT read eval answer keys.`

### Responsibility boundaries

- **Claude:** interprets approved object contracts, selects permitted tools, plans and generates Development code, independently plans QA, classifies logged failures and proposes localized repairs. It does **not** grant credentials or bypass approvals.
- **LangGraph:** orchestrates logical Planning/Development/QA/Repair/Reporting nodes, approval interruptions, role-scoped context and resumable graph transitions. Checkpoints record **where the process is**, not authoritative external job facts.
- **Python run manager + SQLite ledger:** **single factual source of truth** for authorizations, job submission IDs, Databricks job states, source/artifact hashes, job outputs, spend and object-level status. Ensure idempotent submission keys and restart reconciliation.
- **Python job watcher:** polls Databricks *outside a long-lived graph node*; persists observations in SQLite, emits events and resumes the appropriate LangGraph checkpoint when a job finishes. Graph nodes submit/await work, not busy-loop for hours.
- **FastAPI Business APIs:** validate and execute allowlisted actions using scoped server-side credentials (the **orchestrator principal [v4.1·C2]**). Tool surfaces expose bounded operations, never arbitrary SQL/shell/network access.
- **Databricks:** executes notebooks under the **Development or read-only QA service principal** with Unity Catalog and compute/network restrictions. Databricks job state is primary evidence of execution, reconciled into the SQLite ledger.
- **Human:** authorizes run budgets/privileges and scope changes, clarifies unresolved mapping semantics, reviews failing assertions, approves cross-notebook behavior changes and signs off each object independently from execution status.

**Conflict and recovery rule:** If a LangGraph checkpoint disagrees with SQLite or a live Databricks run, **reconcile job facts from Databricks into the SQLite ledger first**, then resume/rebuild graph position from persisted facts. Do not double-submit jobs after crashes. The SQLite ledger contains the definitive *recorded facts*; LangGraph checkpoints only express workflow progress.

**Framework decision:** LangGraph is required from the agent phase onward, but a single controlled Claude-based graph is sufficient; do not create separately deployed agent microservices without evidence of need.

---

## 8. Business APIs versus Agentic APIs — separate action surfaces

Maintain **two API categories**; do not give Claude direct database or cloud control.

### A. Business/Tool APIs (perform real, authorized tasks)

Examples of proposed backend capabilities (API shapes and endpoints to be designed in a later phase):

1. Inspect an uploaded DOMD/source file and return structured metadata and parsing issues.
2. Resolve an object-scoped contract including mapping, joins, business rules, and source dependencies.
3. Inspect allowed Databricks catalogs, schemas, volumes, tables, and compute capabilities.
4. Verify/provision pre-approved sandbox resources with idempotent operations, **including the run's Bronze, curated and evidence schemas and their per-run grants [v4.1·C3]**.
5. Deterministically stage/ingest uploaded source data into the run's Bronze schema (raw strings + audit metadata) and return verified row counts, schema and an ingestion log.
6. Save, retrieve and version notebook artifacts with source lineage and content hashes.
7. Statically scan and approve an immutable notebook revision, then import it into an allowlisted workspace path.
8. Submit Development/QA notebook jobs with approved compute/settings and the correct **run-as service principal**, subject to job and timeout caps.
9. Poll/get Databricks run state, error trace, outputs and pertinent metrics; support **Databricks-side cancellation**, not just stopping the graph.
10. Collect QA evidence (exit-value summary + evidence-volume file, Section 10C), record QA findings, repair changes, artifact links, and final evidence.

**Not every business endpoint becomes an LLM tool.** In the API validation phase, group candidate APIs by **P1 (essential), P2 (useful), P3 (defer)**, then consolidate overlapping operations. Prefer a compact tool inventory with specific names, JSON schemas, concise descriptions, scoped identities, explicit side-effect labels, timeouts and useful failure responses.

### B. Agentic APIs (frontend ↔ harness entry points)

Examples:

- Create/retrieve a project and run; upload input bundle.
- Submit an instruction and request an intake plan; **confirm object IDs and `N` when intake reports them as unresolved [v4.1·C6]**.
- Review clarifications, **pre-call** Claude budget, Databricks compute profile, job caps, permissions and authorizations.
- Start/cancel/resume an authorized workflow; cancellation requests must propagate to active Databricks jobs and show confirmed/unconfirmed cancellation states.
- Stream object-level events and inspect agent/tool activity.
- Retrieve artifacts, versions, QA report and final run summary; **record per-object signoff [v4.1·C12]**.

The frontend talks to **Agentic APIs**; the harness calls only permitted **tool capabilities**; tools invoke Business APIs/services. Reuse one FastAPI backend, not separate unrelated applications for each layer.

---

## 9. Agent harness design — controlled long-running workflows

The agent system is **Claude + LangGraph orchestration + typed tools**, not Claude alone. LangGraph coordinates the bounded planning, Development, QA, Repair, and reporting nodes using explicit state transitions.

### Required harness building blocks

1. **Claude-first model gateway:** configurable exact supported model ID, API credentials from secrets, token/cost usage capture, **pre-call worst-case cost check (Section 12A) [v4.1·C8]**, and a provider interface that could support another model later. Do not add a fake multi-provider picker until those providers are actually connected.
2. **Compact system prompt:** goal, safety boundaries, tool-use rules, evidence requirements, ambiguity handling, completion definition, and concise behavior. Put object-specific details into retrieved context rather than a huge global prompt.
3. **Tool inventory:** prioritized typed tool schemas. Tools return structured, bounded, attributable observations, not unlimited raw logs.
4. **LangGraph decision and routing loop:** understand → select tool or generate artifact → observe result → update shared graph state → route to continue, clarify, QA, repair or stop. Limit iterations per **bounded work segment**, not one tiny total limit that makes the two-object run impossible.
5. **LangGraph checkpointed workflow position:** active object, next node, selected tool action, bounded decision summaries and artifact references. **SQLite run-manager records are authoritative** for job facts, budgets, artifact hashes and per-object outcomes. Never store or expose private chain-of-thought; checkpoints must survive restart and be reconcilable.
6. **Context engineering:** compact older history and bulky tool outputs, but **retain exact DOMD rules, critical data types, failing stack traces, hashes, prior decisions, and tool identity links**. Do not compress away evidence required for correct repairs.
7. **Decision log:** timestamped run/object/step IDs, tool chosen, brief rationale/decision summary, inputs referenced, observed result, changes, estimated cost, next step. Do not expose model internal reasoning.
8. **Bounded recovery:** retries, timeouts, cancellation, resumable terminal/partial outcomes, and per-object isolation.
9. **Evidence gate:** an LLM-produced phrase like "success" is not proof. Databricks task records and QA outputs determine factual execution status.

**Agent can choose what to do next within authorized capabilities**, but a run manager must still enforce technical prerequisites: no QA assertion on a target that has never been built, no write outside the run's sandbox schemas, no job submitted with missing compute authorization, no silent cost overrun, and no fake run completion.

### Specialized AI roles (as LangGraph nodes within one controlled workflow)

- **Requirements/Planning role:** extracts the object graph and scoped mapping contract; flags genuinely missing semantics; **reports any difference from the intake object list, which triggers re-approval (Section 10A) [v4.1·C6]**.
- **Development role:** designs and writes object-specific PySpark curation code.
- **QA role:** independently derives assertions using a **separate role-scoped input envelope** (approved object DOMD contract, Bronze source schemas, target schema, permitted source-data characteristics and KB QA conventions). **Before QA notebook generation, it may not see Development notebook code, Development prompts, Development chain-of-thought/decision summaries or Development-generated test expectations.** After the QA artifact is sealed, execution/evidence comparison may observe actual target data and errors. **[v4.1·C9]** Before each QA generation call, the run manager stores an immutable **QA input manifest** (every included item with its artifact ID and hash, plus an automated check that no Development artifact ID appears) and the rendered request with secrets removed. The QA call is refused if the manifest check fails.
- **Repair role:** processes **only eligible code exceptions**, inspects the failing revision and logs, proposes a minimal auditable patch and does **not** change QA assertion expectations. Development edits in response to a **legitimate failing QA assertion** require separate human authorization. **[v4.1·C11]** Repair context is isolated by notebook type: repairing a **QA** notebook uses the QA notebook, its error and the stored QA input envelope, **never Development code**; repairing a **Development** notebook uses the Development notebook, its error and the object contract, **never QA code or QA expectations**.
- **Reporting role:** summarizes actual tool evidence, not inferred success.

These are **logical responsibilities**, not a demand to build five autonomous networked agents.

---

## 10. Execution behavior — after pressing Run

### A. Unpaid intake → single run approval → paid interpretation

1. **Unpaid technical intake** uses Python/OpenPyXL/CSV parsing to verify file integrity, inventory sheets, enumerate candidate logical objects, compare declared source files, and flag missing information. No paid LLM requests occur during this stage; no purported semantic decisions are made by these checks.
2. **[v4.1·C6] Minimum supported DOMD structure.** Deterministic object counting requires the DOMD to contain:
   - an **object inventory** sheet (or an agreed equivalent marker) listing each curated object's ID (e.g. `O01`), name, target table and declared grain;
   - a **source inventory** listing the source files/tables;
   - one or more **mapping** sheets in which each row carries the object ID it belongs to. Exact sheet and column names (with accepted alternatives) are finalized in Phase 0.1/0.2. If the object inventory is missing or unreadable, intake reports `N = unresolved`; the user must confirm the object IDs and `N` in the UI, and that confirmed list becomes the approved scope. Intake never guesses `N` from source-table counts.
3. The system displays `N` discovered (or user-confirmed) objects, `N = 2` flagship boundary, the run's planned `poc_dev` schemas, orchestrator/Development/QA service-principal availability, the selected compute profile, maximum job submissions and per-job/runtime timeouts, and the **per-run Claude budget (configured)**.
4. **One explicit per-run authorization** enables model calls and approved Databricks work *within those bounds*. Ask for fresh authorization only to increase an already approved budget/privilege/cap or change scope. A rejected or insufficient budget prevents chargeable steps.
5. **Claude** interprets the approved input contracts and reasons about joins, target grains, transformations and QA obligations. Unknown material business rules trigger a clarification state, not fabricated logic.
6. **[v4.1·C6] Scope reconciliation.** If Claude's interpretation finds a different set of objects than the approved list (a different `N`, different object IDs, or a materially different source dependency for an object), the run moves to `awaiting_approval` with the difference shown. No Databricks work starts until the user approves the new scope or ends the run. Model spend already used for planning stays recorded against the run.

### B. Prepare the data safely

- Verify UC catalog (default **`poc_dev`**), allowed paths, service-principal grants and compute before provisioning.
- **[v4.1·C3]** Create the run's `_bronze`, `_curated` and `_evidence` schemas (and the staging and QA evidence volumes) as the orchestrator principal, then apply the per-run grants for the Development and QA principals (Section 4A).
- Idempotently provision only approved resources; log created/reused assets.
- Use **deterministic ingestion** into the run's Bronze schema, preserving raw CSV text values and recording ingestion metadata and row-count evidence.
- The POC intentionally uses **Bronze → curated**, without an intermediate Silver layer.

### C. Develop, independently design QA, and execute

- Fetch only the object-scoped DOMD/KB context required for that object.
- Claude Development generates a PySpark curation artifact with the approved grain and an **idempotent MERGE or scoped overwrite** contract, writing only to the run's curated schema.
- A **separate QA-generation node** receives only the approved DOMD object contract, Bronze schemas, target schema and scoped QA guidance—not Development code or its reasoning—and creates an immutable QA artifact with explicit assertions. The QA input manifest is stored first **[v4.1·C9]**.
- Pre-import checks validate Python syntax/notebook structure, disallowed operations and destination allowlists; reject unsafe/unparseable artifacts. These checks cannot alone make generated code safe.
- Import immutable revisions with matching hashes. Execute Development under the restricted **Development** identity. Execute QA under the **read-only QA** identity **only after prerequisites exist**.
- **[v4.1·C4] QA evidence channel.** Each QA notebook returns results two ways:
  1. **Exit-value summary:** a small, schema-validated JSON object passed to the notebook exit value (run ID, object ID, QA revision hash, assertion counts by status, overall verdict, and the path and SHA-256 of the evidence file). Keep it well under Databricks' exit-value size limit.
  2. **Detailed evidence file:** a JSON file (optionally with an HTML rendering) written to `poc_dev.run_<run_id>_evidence/qa_evidence/<object_id>/<qa_revision_hash>.json`, listing every assertion with its ID, description, DOMD rule reference, expected value, observed value, status (`pass | fail | error | skipped`) and a bounded sample of offending keys. The backend reads the file as the orchestrator principal, checks its hash against the summary, and records it in the SQLite ledger. A missing, unparseable or hash-mismatched evidence file makes the QA result `qa_error`, never `qa_passed`.
- Continue independent, eligible objects even if another object fails. A blocked dependent job becomes `skipped`/`blocked` with a reason, not `passed`.

### D. Classify failure before deciding on any repair

| **Failure class**                           | **Example**                                                                                 | **Allowed response**                                                                                                                                                                                                                  |
| ------------------------------------------- | ------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Infrastructure / permissions**            | Compute unavailable, auth failure, network outage, insufficient UC grant                    | Bounded infrastructure retry if safe and authorized (counted toward the job cap, Section 12B); otherwise `blocked`/`failed`. **No AI notebook repair**                                                                                |
| **Security-scan rejection [v4.1·C5]**       | Pre-import gate finds a forbidden pattern or unparseable code                               | Rejected revision and reason preserved. Eligible for **one** targeted repair within the same repair bound, and the patch must remove the flagged construct; a second rejection is terminal (`scan_rejected`) and goes to human review |
| **Development or QA code exception**        | Syntax/runtime failure, unresolved column, erroneous join expression, valid code bug        | **Eligible for targeted Claude repair** of the faulty notebook, new immutable revision, pre-import scan, rerun within limits                                                                                                          |
| **QA assertion/data/business-rule failure** | Expected-vs-actual mismatch, missing record, duplicate target key, incorrect reconciliation | **No automatic repair or assertion weakening.** Preserve FAIL and evidence; optionally provide diagnosis and request human decision                                                                                                   |
| **Ambiguous specification**                 | Unknown join/grain/expected null behavior                                                   | Request human clarification; do not invent a value or key                                                                                                                                                                             |
| **Scope change [v4.1·C6]**                  | Claude's object list differs from the approved list                                         | `awaiting_approval`; no Databricks work until re-approved                                                                                                                                                                             |
| **Budget/scope/approval exhausted**         | Insufficient remaining model budget, job/time cap reached, unapproved Databricks action     | Stop new paid or privileged work; preserve evidence and wait for explicit authorization or terminate accurately                                                                                                                       |

**Repair boundaries:** Default **at most two** targeted repair rounds per failing notebook (configurable downward; never unbounded); a security-scan repair counts as one of those rounds. No wholesale notebook regeneration as a normal repair method. The Repair role **must not modify expected QA assertion values** to manufacture PASS. It must not change Development code *to satisfy a legitimate failing QA assertion* without recorded human approval; a verified Development code exception may be repaired as code. Repair context isolation follows Section 9 **[v4.1·C11]**. Every patch stores a before/after diff, reason, content hash and new run ID.

### E. Run states, object states and human signoff

**[v4.1·C5] Per-object states** (record transition timestamps, reasons and references):

```
pending
```

`  → contract_ready                       (approved object contract resolved)`

`  → awaiting_clarification ⇄ contract_ready   (material ambiguity)`

`  → dev_generated, qa_generated          (both artifacts sealed; QA manifest stored)`

`  → scanning`

`      → scan_rejected → repairing → scanning        (once; second rejection is terminal)`

`  → dev_running`

`      → dev_failed → repairing → scanning → dev_running   (code exception, ≤ repair bound)`

`  → dev_succeeded`

`  → qa_running`

`      → qa_error → qa_repairing → scanning → qa_running   (QA code exception, ≤ repair bound)`

`  → qa_passed | qa_failed`

`  qa_failed → awaiting_human_decision    (optional diagnosis; never auto-repaired)`

- **Terminal object states:** `qa_passed`, `qa_failed` (a real assertion failure, preserved), `dev_failed` / `qa_error` / `scan_rejected` once the repair bound is used up, `blocked`, `skipped`, `cancelled`, `budget_exhausted`.
- A `qa_failed` means *the assertion reported a real failure*, not that the QA notebook code crashed; `qa_error` means a QA notebook technical exception (or missing/invalid evidence). A `qa_failed` is **not** automatically repaired.
- Development and QA artifacts may be generated in parallel, but QA never **runs** before `dev_succeeded`.

**[v4.1·C5] Run states:**

- **Non-terminal:** `created`, `intake_complete`, `awaiting_approval`, `running`, `awaiting_clarification`, `awaiting_human_decision`, `cancellation_pending`.
- **Terminal:** `success`, `partial_success`, `failed`, `blocked`, `cancelled`, `budget_exhausted`. `budget_exhausted` covers any approved model, job-count or elapsed-time cap.

**[v4.1·C5] Run status roll-up** (applied in this order once no object can make further progress):

1. User cancellation was requested and confirmed → `cancelled` (stays `cancellation_pending` until Databricks confirms).
2. An approved cap stopped work before every object reached a terminal QA result → `budget_exhausted`.
3. Every in-scope object is `qa_passed` → `success`.
4. At least one object is `qa_passed` and at least one is not → `partial_success`.
5. No object is `qa_passed` and at least one is `blocked` for a permission, prerequisite, scope or clarification reason → `blocked`.
6. Otherwise → `failed`.

The final report always shows the per-object breakdown, so a `failed` run caused by correctly preserved QA assertion failures (T7) is clearly different from one caused by technical errors. A run only reaches `success` if its technical acceptance requirements truly completed; **human signoff is a separate dimension**.

**[v4.1·C12] Human business signoff:** recorded **per object** as `pending | accepted | rejected`, with approver, time and notes. The run shows a summary (`accepted` only when every object is accepted; `rejected` if any object is rejected; otherwise `pending`). Signoff cannot be inferred from Databricks task success or QA completion.

**Source of truth:** local **SQLite run-manager records** own the factual run/object states, model budget ledger, Databricks job IDs, artifact versions and acknowledgments; LangGraph checkpoints identify graph node/next action. Job watcher polls Databricks outside the graph's synchronous step, persists events and resumes the graph after observed job completion. Reconcile Databricks state before retry/resume.

### F. Cancellation, report and restart

- Cancellation invokes Databricks Jobs cancellation for **all active jobs** linked to the run, stops new submissions, sets the run to `cancellation_pending`, then records whether Databricks confirms termination. If confirmation is unavailable, keep the truthful `cancellation_pending` observation rather than claiming successful termination.
- Preserve partial artifacts, uploaded source hashes, object contracts, the run's Bronze/curated/evidence schemas **[v4.1·C3]**, notebook revision hashes/diffs, QA input manifests, source-to-target lineage, job IDs/status/outputs, QA failures, spending ledger and open questions.
- On process restart, query live Databricks job states and reconcile SQLite before advancing checkpoints; use idempotent submission keys so a lost response does not duplicate an expensive job.
- Produce a final run report, human review items, and clearly separated **execution**, **QA**, and **signoff** statuses.

---

## 11. Validation, QA, and truthfulness

**AI-owned reasoning:** mapping interpretation, business-rule reasoning, QA design, Development code design, eligible code-error diagnosis, repair suggestions and semantic explanations. Deterministic intake and ingestion remain engineering operations, **not fixture-specific code generators**; do not encode hidden fixture-specific transformations into the product.

**Deterministic engineering controls that must remain:** file integrity, parsing, deterministic Bronze ingestion, typed API validation, Python syntax and pre-import security scanning, allowlisted destinations/compute, least-privilege orchestrator/Development/QA identities, per-run schemas, idempotency, approved token/job/time caps, Databricks run-state verification, QA evidence hash verification, cancellation, artifact hashes and truthful event recording. Static code scanning is **not** a replacement for sandbox permissions.

**QA design expectations:**

- Verify **target-grain** uniqueness and correctness.
- Verify relevant **source-grain** conditions before aggregation when required.
- Cover nulls, duplicates, join completeness, cardinality, boundary values and reconciliations derived from the DOMD.
- Use observed data and object-specific rules rather than static "QA passed" strings.
- **[v4.1·C1]** Run against the real curated output and Bronze inputs using session temp views only; no persistent test tables, no Development notebook invocation, no cleanup writes.
- **[v4.1·C4]** Report through the exit-value summary and the evidence-volume file defined in Section 10C.
- **[v4.1·C10]** Keep evaluation answer keys, mutation scripts and mutated targets in a separate **`eval/`** area, unreadable through the agent's KB and runtime tools.
- Record pass/fail/skipped/blocked with exact assertion evidence; distinguish unsupported or unverified requirements.
- **Independent QA design contract:** only approved DOMD object rules, Bronze schemas, declared target schema and scoped test conventions are fed to QA generation; not Development notebook code or Development reasoning. QA execution can then compare actuals with independently derived expectations.
- **Correct assertion failures are not repair targets.** Technical QA notebook exceptions may be patched without changing assertion meanings or expected values.

**Important safety/correctness rule:** Real execution success does not equal proven business correctness. A notebook completing with no exception is a technical signal only; humans still review business-rule fidelity.

---

## 12. Costs, permissions and operating constraints

### A. Claude model budget and token units

- **Maximum estimated Claude API spending: the configured per-run model budget** (not a workspace-wide, lifetime, billing-account or Databricks budget). Record per-call input/output/cache token accounting and the estimated cost charged against the run before allowing additional calls. This application-side guard **does not guarantee Anthropic billing exactly equals the estimate**.
- **Per-request output token limit:** configure **up to 15,000 output tokens for each individual model request**, *where supported by the selected model/API*. **It is not 15,000 per run.** Detect truncation and continuation safely; never assume one large response fits all four notebooks.
- **Illustrative internal allocation target** (adjust at runtime without exceeding total): Planning/intake semantics **10%**, Development generation **35%**, independent QA generation **30%**, eligible repairs **20%**, final reporting **5%**. The allocation is a planning target, **not separate hard spending caps**; the overall budget wins. Reserve enough for both objects before beginning billable phases and show forecasts/remaining budget.
- **[v4.1·C8] Pre-call worst-case check.** Before every model call, the gateway computes a worst-case cost: *(counted input tokens × input rate) + (requested max output tokens × output rate)*, adjusted for any verified prompt-cache rates. If that worst case exceeds the **remaining run budget minus the reserve still needed for the other object(s)**, the gateway first lowers the requested output limit to fit; if a useful output limit still does not fit, it pauses for approval or stops. At design review, confirm for the chosen model that the worst-case single call for each phase fits that phase's allocation; if it does not, set a lower per-request output limit for that phase.
- Record actual reported usage when supplied by the API; include any supported prompt-cache read/write fees/discounts. Use provider-supported **prompt caching** for repeated unchanged DOMD/KB segments only when verified beneficial.
- Choose an actual supported Claude model ID and verify its pricing during Phase 5/6 design review; never fabricate a current model name or rate. Model choice remains configurable.

### B. Databricks compute authorization and costs

- **Compute spend is separate from Claude's model budget.** Approval must include Databricks compute mode (**serverless when supported/authorized, otherwise an approved small fixed cluster**), region/workspace, run-as identities, scope, job-submission ceiling, per-job timeout and overall elapsed-time cap.
- **[v4.1·C7] What counts toward the notebook job cap:** every Development or QA notebook job submission, including initial runs, reruns after a repair, and infrastructure retries. Deduplicated resubmissions after a lost response (same idempotency key) do **not** count twice. **Bronze ingestion** runs under its own small, separate cap because it is deterministic, repository-versioned code, not AI-generated.
- **Proposed POC configuration pending user approval [v4.1·C7]\:** at most **14 notebook job submissions per workflow run** (4 initial executions + up to 8 repair reruns at two per notebook + 2 infrastructure retries), at most **2 ingestion job attempts per run**, **20 minutes per job**, and **90 minutes total elapsed runtime** (objects proceed in parallel; within an object, jobs run in sequence). These are configurable safeguards, **not guaranteed billing caps**, and may need adjustment based on the chosen compute type. Reaching any of them ends further work as `budget_exhausted`.
- Approval is needed before increasing a cap. Poll efficiently, allow cancellation, and record actual available compute/usage metrics. Never describe the Databricks side as free because Claude is capped.

### C. Identity, secrets and local scope

- Use OAuth **machine-to-machine Databricks service-principal authentication** with **three separate principals [v4.1·C2]**:
  - the **orchestrator** principal (backend only: provisioning, per-run grants, Bronze ingestion, notebook import, job creation/run-as assignment, polling, cancellation, evidence collection; never a run-as identity for generated code);
  - the **Development** principal (read the run's Bronze, write only the run's curated schema);
  - the **QA** principal (read-only on the run's Bronze and curated schemas; write only the run's QA evidence volume). All are scoped to `poc_dev`, approved workspace paths and selected compute. No personal token or model-visible credentials.
- Restrict compute/network egress and notebook APIs according to environment support. Perform pre-import scans for forbidden code and credentials; deny unsafe artifacts before job submission. Keep all secrets in local untracked/secret configuration, never notebooks, screenshots, prompts, logs or archives.
- Frontend/backend is **single-user local-only**, without an app authentication flow for the demo. Bind to loopback, restrict CORS to local UI, and never expose the backend publicly in this mode.
- **Development practice:** one canonical VS Code repository, minimal targeted patches, preserved immutable notebooks, no silent `.env` rewrites and no unapproved cloud operations.

### D. Approval policy

- **Deterministic intake is free of Claude calls and Databricks billable work.** The user must approve the **entire bounded run** (model/compute/permissions limits and object scope) **before the first paid AI request or chargeable Databricks action**.
- Do **not** prompt before every Claude call if already within the approved envelope. Re-approval is required for a *change in privileges, resource/budget ceiling or object scope [v4.1·C6]*, not for an ordinary retry within existing limits.
- On budget exhaustion, permission denial or unsafe notebook, stop the affected task, preserve evidence and report the accurate state. A business ambiguity requires a human clarification regardless of budget availability.

---

## 13. Recommended stack — keep it lean

| **Layer**                    | **Proposed starting technology**                            | **Why**                                                                                                    |
| ---------------------------- | ----------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------- |
| Frontend                     | React + TypeScript + Vite                                   | Local project/run UI, approvals, job status, per-object evidence, human signoff                            |
| Backend + typed APIs         | Python, FastAPI, Pydantic                                   | Business APIs and agentic entry points in one app                                                          |
| Agent orchestration          | Claude API + LangGraph + typed Python tools                 | State-aware planning, Development, QA, Repair and reporting through one controlled graph                   |
| Model abstraction            | Small model gateway interface                               | Centralize credentials, usage, pre-call cost checks, limits, provider choice                               |
| Knowledge/contract retrieval | OpenPyXL + scoped contract store + Markdown KB search       | Structure-first retrieval; RAG/vector store only if justified                                              |
| Data platform                | Databricks, Unity Catalog, Delta, PySpark, Databricks Jobs  | Real data processing and execution plane; no Azure-specific assumption                                     |
| Databricks connectivity      | Databricks Python SDK                                       | Authorized UC/workspace/jobs integration, as the orchestrator principal                                    |
| Factual run state/history    | **SQLite** + immutable artifact store                       | Authoritative local facts: jobs, object states, budget, approvals, hashes, QA manifests; **no PostgreSQL** |
| Workflow checkpoints         | LangGraph checkpointer (segregated logical namespace)       | Graph position only; reconcile with SQLite ledger and real Databricks jobs                                 |
| Job watcher                  | Python worker + Databricks Jobs API                         | Poll outside graph nodes; resume graph, propagate cancellation and reconcile retries                       |
| Runtime identity             | OAuth M2M Databricks service principals                     | **Orchestrator [v4.1·C2]**, Development scoped-write and read-only QA principals                           |
| Live updates                 | Server-Sent Events (SSE)                                    | Stream authentic run events to the UI **[v4.1·C13]**                                                       |
| Tests                        | Pytest, typed API tests, mocked SDK tests, live sandbox E2E | Technical proof separate from model semantics                                                              |

Choose technologies according to their need in **this** POC; avoid importing optional infrastructure by default. RAG/Chroma remain optional; **LangGraph is a core dependency**. Do not store runtime evaluator answers in the application workspace exposed to the agent.

---

## 14. Required milestones — gated incremental development

**Critical:** The goal is to deliver a working POC through small complete slices, **not** ask Claude to generate a full frontend/backend/agent project in one call. Each phase has a reviewable artifact and a test/approval gate.

| **Phase / future prompt**                | **Deliverable for Databricks Automation**                                                                                                                                                                  | **Acceptance gate before moving on**                                                                                                  |
| ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| **0 — Idea approval**                    | This blueprint, decision register and repository scope                                                                                                                                                     | Confirm scope (`N = 2`), fake data, three run identities, per-run schema layout, free intake → paid approval order and job/model caps |
| **0.1 — Engineering KB**                 | Detailed `_ENGINEERING_KB` docs: DOMD patterns and minimum structure, security boundary, fake-data rules, QA isolation and evidence format, failure taxonomy, run/object states                            | Knowledge complete, consistent, reviewed; no application code                                                                         |
| **0.2 — Fixtures + platform foundation** | Synthetic two-object DOMD + raw CSVs in `_FIXTURES/`; expected outcomes under `eval/`; O01/O02 grains; service-principal, per-run schema and grant design                                                  | Fixture self-consistency, read-only QA grants and evidence-volume-only QA writes verified in plan, no agent                           |
| **1 — Business APIs**                    | FastAPI services: unpaid intake, scoped per-run provisioning, deterministic ingestion, static notebook security gate, artifacts, job submission/poll/cancel, QA evidence collection                        | Mock/integration tests for authorization and idempotence; no agent                                                                    |
| **2 — API validation/prioritization**    | P1/P2/P3 list; compact candidate tool inventory; side-effect/approval classification                                                                                                                       | Approve minimal tool surface; no tool-calling agent yet                                                                               |
| **3 — Frontend**                         | React project/run UI, file uploads, prompt box, plan view, run monitor, history, artifacts using **labeled mock events**                                                                                   | Interaction/UI reviewed; no claim of live execution                                                                                   |
| **4 — Frontend/backend integration**     | Connect uploads, **pre-LLM approval**, `N` confirmation, object states, SSE, cancel, history, downloadable evidence, per-object signoff; labeled test events permitted                                     | UI/API and authorized cancellation behavior verified **without Claude**                                                               |
| **5 — LangGraph harness DESIGN DRAFT**   | Graph nodes/edges, QA input isolation and manifest, repair isolation, SQLite-vs-checkpoint truth boundary, job watcher, failure classes, state roll-up, token budgets and pre-call checks, identity grants | Architect/user approves design **before agent-harness implementation or paid app model calls**                                        |
| **6 — LangGraph harness implementation** | Connect approved Claude + scoped tools + isolated QA/Repair nodes, checkpointing, job watcher, controlled service identities                                                                               | Offline tool/graph security tests, then a controlled Databricks sandbox pilot                                                         |
| **7 — End-to-end testing**               | Explicitly approved one-object developer slice → two-object/four-notebook flagship → alternate two-object fixture; invalid-count, QA-fail, cancel, budget and rerun-isolation probes                       | Actual Databricks run/QA evidence and read-only QA enforcement; all deviations documented                                             |
| **8 — Improvements**                     | UI polish, performance, cost efficiency, better troubleshooting, optional RAG/model selector/advanced graph optimizations                                                                                  | Prioritize findings from evidence; avoid scope creep                                                                                  |

### Implementation sequence inside Phase 7

Before attempting all four notebooks, prove **one complete object from uploaded file to final QA evidence**. Only then expand to the approved two-object fixture and finally an alternate fixture with two curated objects. This is more reliable than repeatedly changing the whole application after a costly end-to-end failure.

**No phase skipping:** Do not build Claude harness during the frontend-only phase; do not rewrite business APIs under the guise of tool integration; do not claim the POC is complete from mocked tests.

---

## 15. Acceptance tests that define a real POC

| **Scenario**                              | **Required observed result**                                                                                                                                                                                                                                                                |
| ----------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **T1 — One-object development slice**     | Explicit test-mode approval for `N = 1`; real Bronze/Development/QA execution and Databricks job IDs; **not** final flagship acceptance                                                                                                                                                     |
| **T2 — Flagship scenario**                | Four wholly synthetic Bronze sources produce **O01: encounter grain** and **O02: claim grain**, two Development + two QA notebooks, accurate object-level statuses and actual Databricks evidence                                                                                           |
| **T3 — Input flexibility / scope**        | Variable source/map counts with **N = 2** work; `N ≠ 2` flagged; standard runs are blocked unless explicitly permitted test/expanded scope. **[v4.1·C6]** A Claude-detected object list that differs from the approved list moves the run to `awaiting_approval` before any Databricks work |
| **T4 — Bad/missing inputs**               | Deterministic intake catches unreadable files; **a DOMD without an object inventory yields `N = unresolved` and requires user confirmation [v4.1·C6]**; material semantic ambiguity becomes a Claude/human clarification after budget approval; no invented source fields                   |
| **T5 — Source-grain / aggregation trap**  | Required line/payment validations performed at source grain before claim-level aggregation; independently expected financial checks remain intact                                                                                                                                           |
| **T6 — Recoverable code exception**       | Real stack trace, correct failure class, minimal AI patch, new immutable artifact, static scan and bounded real rerun                                                                                                                                                                       |
| **T7 — Genuine QA assertion failure**     | A correct failing assertion is preserved; **no automatic expected-value edits or Development changes to game PASS**; report distinguishes it from technical failure                                                                                                                         |
| **T8 — Independent object handling**      | Failure of O01 does not hide or cancel eligible O02 work; object and run terminal states follow the roll-up rules                                                                                                                                                                           |
| **T9 — Pre-call model/compute approval**  | **Zero Claude calls before authorization**; budget/job/timeout caps enforced, including the pre-call worst-case check; partial evidence persists on exhaustion                                                                                                                              |
| **T10 — Auditability / restart**          | SQLite facts link contract, file hash, notebook revision, Databricks job, cost, state transition and graph resume; no duplicate submissions after restart                                                                                                                                   |
| **T11 — Runtime least privilege**         | Dev principal cannot write outside the run's curated schema; QA principal cannot mutate any table and can write only the run's evidence volume; **no AI-generated notebook ever runs as the orchestrator principal [v4.1·C2]**; rejected notebook patterns never reach Jobs                 |
| **T12 — Failure taxonomy**                | Permissions/infrastructure do not trigger code repairs; code exceptions may be repaired; security-scan rejection gets at most one repair; QA assertion failure triggers diagnosis/human review                                                                                              |
| **T13 — QA independence**                 | **[v4.1·C9]** The stored QA input manifest and rendered request for each QA generation call show the approved DOMD and schema contracts and contain no Development artifact ID, code or reasoning; QA-repair context likewise excludes Development code                                     |
| **T14 — Idempotency**                     | Re-execution/recovery of an approved Development revision does not duplicate curated rows or change the target grain unexpectedly                                                                                                                                                           |
| **T15 — Cancellation propagation**        | User cancellation stops new submissions, sends cancel requests to active Databricks runs, records confirmed vs `cancellation_pending` accurately                                                                                                                                            |
| **T16 — Evaluator isolation**             | Runtime KB/tool calls cannot access `eval/`; offline evaluator detects a deliberately mutated target without supplying the oracle to Claude                                                                                                                                                 |
| **T17 — Run isolation [v4.1·C3]**         | Two runs on the same fixture produce separate Bronze/curated/evidence schemas; the second run neither duplicates nor overwrites the first run's tables; the first run's evidence remains readable                                                                                           |
| **T18 — QA evidence integrity [v4.1·C4]** | Every QA verdict in the ledger matches a hash-verified evidence file; a missing or tampered evidence file yields `qa_error`, never `qa_passed`                                                                                                                                              |

Tests must explicitly distinguish **mock/unit success**, **LLM/agent quality**, **security boundary checks** and **live Databricks execution**. A successful offline test never justifies a live-execution claim.

---

## 16. Definition of done

The initial POC is complete when a reviewer can:

- Upload a supported DOMD with **two curated objects** and completely synthetic source files, with their real logical source dependencies, documented grains and an independently approved intake plan.
- Inspect **deterministically ingested, raw-string Bronze** with ingestion audit fields and real row-count evidence in the run's own `poc_dev` Bronze schema.
- Open one Development and one **QA-design-isolated** notebook for each accepted curated object; the stored QA input manifest shows no Development code in the QA-generation inputs.
- Verify the imported notebooks, actual Databricks execution job IDs and terminal states.
- See QA assertions and observed outputs from hash-verified evidence files rather than agent-written generic PASS summaries.
- Inspect at least one representative real failure, the resulting **targeted** repair (if recoverable), changed artifact revision, and rerun evidence.
- See accurate per-object technical state, run status derived by the roll-up rules, **separate per-object business signoff**, meaningful failure-class handling, and continued independent processing where possible.
- Inspect source lineage, a **single pre-paid-call approval**, job/compute/time limits, the three OAuth M2M roles, decision summaries, execution timings, and per-run model vs Databricks resource accounting.
- Review and approve business-rule correctness separately from technical execution status.
- Repeat the workflow with another supported **two-object fixture** without source-count assumptions, hard-coded mapping rules or per-object scripts, and preserve idempotency and run isolation on reruns.
- Verify that **only executable safe-reviewed artifact revisions** are imported, QA has read-only catalog access, generated code never runs as the orchestrator, cancellation reaches active Databricks jobs and `eval/` answer keys remain isolated.

**Delivery rule:** A run must end in a truthful terminal status. A budget-exhausted or partially successful run is a legitimate result to report, but **not** proof of a fully successful end-to-end acceptance test.

---

## 17. Fixed decisions and remaining design-approval items

### Product decisions established by this IDEA

- **Databricks Automation** is a new local single-user POC in one stable repository. The product does not require PostgreSQL, enterprise SSO or deployment infrastructure.
- **React/TypeScript + FastAPI + Claude + LangGraph + Databricks SDK + Unity Catalog/Delta/Jobs**; tools and business APIs are separate from agentic/UI entry points.
- **Two curated objects for formal acceptance:** O01 encounter-level grain and O02 claim-level grain; *discover* `N` dynamically from the minimum supported DOMD structure (or user confirmation), block nonstandard counts until separately permitted, re-approve on scope change, and permit `N = 1` only for a specifically authorized developer pilot.
- **Paid model approval occurs after unpaid deterministic intake and before any Claude calls.** One approval governs bounded run activity; reapprove only on cap/privilege/scope change.
- **Configured total estimated Claude API budget per workflow run; 15,000 output tokens means per-request maximum**, if supported by the chosen model, lowered when the pre-call worst-case check requires. Separate Databricks compute/timeout/submission policy.
- **Per-run schemas** (`run_<id>_bronze`, `_curated`, `_evidence`) in `poc_dev`; **deterministic Bronze ingestion** using raw-string columns and ingestion metadata; no Silver layer; curated `MERGE`/scoped overwrite is idempotent.
- **Three dedicated OAuth M2M service principals:** orchestrator (backend only, never run-as for generated code); constrained Development writes; **read-only QA** that may write only the run's evidence volume. Static notebook checks, allowlisted compute/paths and network restrictions remain required.
- **Independent QA generation** receives approved requirements and schemas, *never Development code or rationale*, proven by a stored QA input manifest. QA reads real curated output only and reports via exit-value summary + evidence file. QA assertion failures are preserved for human review; only actual code exceptions (and one security-scan fix) qualify for AI repair; repair context is isolated by notebook type.
- **SQLite run manager is the authority on recorded facts; LangGraph checkpoints track progress.** A Python job watcher polls/resumes; cancellations propagate to Databricks. Run status follows the roll-up rules; signoff is per object.
- All test data is fictional; uploadable inputs live in `_FIXTURES/`, evaluation answer keys and mutations under **`eval/` outside runtime**; technical PASS is not human signoff.

### Items to confirm at Phase 0 / design review (no guessing)

- Exact live Anthropic model ID, token pricing, prompt-caching availability and a reasonable real per-call cost reserve; per-phase output limits that pass the worst-case check.
- Databricks workspace/account, authorized creation of the **three** service principals, the permission letting the orchestrator launch jobs as the Development/QA principals, UC grants, compute type, egress policy and approved schema/workspace paths.
- Whether the **proposed** `14 notebook job submissions / 2 ingestion attempts / 20 minutes per job / 90 minutes total` profile fits sandbox limits and acceptable compute spending.
- **Retention and cleanup policy** for earlier runs' schemas and evidence volumes, and the schema-naming format for `<run_id>`.
- Final DOMD worksheet/column variations, including the exact object inventory, source inventory and mapping sheet names, and documented supported fixture contracts (without copying proprietary names or data).
- QA evidence JSON schema (fields, size bounds for the exit-value summary and offending-key samples).
- Selected typed tool catalog (P1/P2/P3), final URLs and local CORS settings, optional knowledge search/RAG.
- LangGraph checkpointer/storage implementation, durable job watcher startup/recovery, SQLite record design, cancellation/reconciliation and UI approval details.
- Final per-object code-repair bound (proposal: max **two** rounds per failed notebook); any reduction to fit the authorized total compute/model budget.

**Any unapproved/cloud-specific setting remains a proposed design choice, not an assertion that the environment has it.**

---

## 18. How Claude should use this IDEA file first

**First objective: understand and review the blueprint. Do not build the entire POC immediately.** This file is self-contained; no external reference ZIP is required to understand it.

Claude should:

1. Read **all 18 sections and the change log** of `Databricks_Automation_IDEA_v4.1.md` and identify any contradictions before implementation.
2. Restate the exact objective, two-object acceptance boundary, O01/O02 intended grains, synthetic-only source design, per-run schema layout, the three runtime identities, QA independence and evidence channel, and human review requirements.
3. Propose a **phase-by-phase implementation plan** aligned to Section 14 and an organized single-repository layout. Keep `eval/` separate from the runtime agent's retrievable content.
4. Present a specific permissions/run-as design, a pre-call approval flow, a versioned artifact/job lifecycle, separate per-object and signoff states with the run roll-up rules, a SQLite-vs-LangGraph authority policy and a Databricks cancellation/restart mechanism.
5. Present the **proposed** model and Databricks cost/time/job settings as approval questions; do not assume credentials, model pricing, compute mode or current grants.
6. Give explicit Phase 0.1 deliverables and acceptance gates, then **stop**. No code generation, installations, infrastructure provisioning, `.env` changes, Databricks jobs or paid AI-in-application test runs yet. Actual work begins with a separate, approved Phase 0.1 prompt.

### Suggested initial message

> Read `Databricks_Automation_IDEA_v4.1.md` in full and treat it as the authoritative source for my Databricks Automation POC. First give me an architectural understanding, identify any remaining decisions or risks, and propose the incremental phase plan and acceptance gates. Focus on two curated objects (O01 encounter, O02 claim), LangGraph, least-privilege Databricks execution with three service principals and per-run schemas, independent QA generation with stored proof, accurate evidence and per-run Claude budgeting. Do not implement anything until I approve Phase 0.1.

---

**Product statement:** A **Claude-powered, LangGraph-orchestrated, tool-driven Databricks engineering assistant** that converts fully synthetic DOMD/source inputs into real, idempotently curated Delta objects and independently QA-tested PySpark notebooks **under restricted, per-run service-principal identities**, with bounded code repairs, truthful job evidence, independent human signoff and explicit model/compute authorization.