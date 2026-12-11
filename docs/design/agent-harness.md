# Agent harness design (draft for approval)

**Status: design only.** Nothing in this set of documents is implemented. No LangGraph code exists, no model has been called, nothing has been installed, and Databricks has not been touched. Phase 6 starts only after the approvals in the [approval checklist](../history/phase-5-approval-checklist.md).

## The document set

| Document | Covers (prompt section) |
| --- | --- |
| This page | System boundaries and architecture (A), scenario walkthroughs and test mapping (I) |
| [State and routing](state-and-routing.md) | Graph topology, node contracts, state schema, interrupts, roll-up (B) |
| [Run ledger and watcher](run-ledger-and-watcher.md) | SQLite facts, processes, job watcher, restart and cancellation (C) |
| [Tools, context and QA isolation](tools-context-and-qa-isolation.md) | Tool inventory, controlled tool loop, context building, QA and repair isolation (E, F, part of D) |
| [Model budget and security](model-gateway-budget-and-security.md) | Model gateway and budget (D), failure taxonomy and security (G), data plane and notebook format (H) |
| [Approval checklist](../history/phase-5-approval-checklist.md) | Decision register, unverified items, dependencies to approve (J) |

## What was reviewed

This design is built from what exists in the repository, not from a fresh API:

- **Specification and decisions:** the product specification v4.1 and its decision register.
- **Knowledge base:** the `_ENGINEERING_KB/` pages on approval, budget, failure classes, repair, states and roll-up, QA independence, notebook security and Databricks operations.
- **Run manager:** `app/backend/dbxauto/runs.py`, which owns approvals, states, scans, jobs, evidence, cancellation and the safe start.
- **Ledger:** `ledger.py`, with WAL, busy timeout, short `BEGIN IMMEDIATE` transactions and event provenance, as chosen in Phase 4.
- **Job and evidence services:** `jobs.py` (idempotency keys, caps, classification, reconcile) and `evidence.py` (exit summary, file hash, verdict precedence).
- **Typed tools:** `tools.py`, the Phase 2 P1 tools, with role scopes, bounded results and structured errors.
- **Knowledge retrieval:** `knowledge.py`, restricted to `_ENGINEERING_KB/` with QA-retrievable scopes.
- **Scanner:** `scanner.py`, which reads the Databricks source format cell by cell.
- **Contracts:** `contracts.py`, which builds the per-object contract from the DOMD.
- **Phase 4 API and integration:** the API in `docs/api/agentic-entry-apis.md` and the [Phase 4 integration report](../history/phase-4-integration-report.md).

## Design in one paragraph

A person uploads a DOMD and CSVs. The free deterministic intake runs in the backend, and the person approves one bounded envelope. Only then does a run's graph start. The graph runs in the backend process and is checkpointed to its own SQLite file. Its first node checks the approval, and every node that calls Claude sits behind that check. Claude acts only through the Phase 2 typed tools, and each call goes through the run manager, which enforces scope, caps, states and identities. Databricks is reached only by the orchestrator principal through the Databricks SDK. Generated notebooks run as the Development or QA principal, never as the orchestrator. A separate watcher process observes jobs and writes the observations to the SQLite ledger first; the graph then resumes from those recorded facts. QA is generated from a sealed, recorded input manifest and judged from a hash-verified evidence file. Failures are classified by code, not by model judgment. Repairs are bounded, and a genuine QA failure always goes to a person.

## A. Components and boundaries

```text
 Browser (React UI)
   │  HTTP + Server-Sent Events, loopback only
   ▼
 FastAPI app process ─────────────────────────────────────────────────────────────┐
 │  Agentic entry APIs (create, intake, confirm N, approve, start, answer,        │
 │  re-approve, decide, signoff, cancel, events)                                  │
 │                                                                                │
 │  Deterministic services (no model):                                            │
 │    intake · contracts · approval · provisioning · Bronze ingestion ·           │
 │    static scan · artifact store · job service · evidence verifier · roll-up    │
 │                 ▲ typed calls only                                             │
 │  Graph executor (LangGraph, one thread per active run)                         │
 │    nodes ──► Tool registry (Phase 2 P1 tools, role-scoped) ──► run manager     │
 │    nodes ──► Model gateway ──► Claude API          (network, HTTPS)            │
 │                                                                                │
 │  ledger.sqlite (facts, WAL)      checkpoints.sqlite (graph position)           │
 └───────────────▲────────────────────────────────────────────────────────────────┘
                 │ SQLite (same file, separate connection, WAL + busy_timeout)
 Job watcher process ── polls ──► Databricks Jobs API as orchestrator (network)
                 │
 Databricks workspace (network, HTTPS, OAuth machine-to-machine)
   orchestrator principal: create per-run schemas and volumes, grants, Bronze load,
                           notebook import, job submit, cancel, read evidence file
   Development principal:  run-as for Development notebooks; writes run_<id>_curated only
   QA principal:           run-as for QA notebooks; reads Bronze + curated,
                           writes run_<id>_evidence volume only
```

**Boundary types:**

| Boundary | Kind |
| --- | --- |
| Browser and FastAPI | Local HTTP on 127.0.0.1, plus SSE |
| Graph executor and run manager / tool registry | In-process Python calls |
| Run manager and ledger | SQLite file |
| Watcher and ledger | SQLite file, from another OS process |
| Graph and checkpoints | SQLite file (separate) |
| Model gateway and Claude | Network (HTTPS) |
| Orchestrator adapter and Databricks | Network (HTTPS, OAuth M2M) |
| Watcher and Databricks | Network (HTTPS), read-only job calls plus cancel when told |

**Three OAuth service principals.** Only the orchestrator's client credential is loaded by the backend, from the process environment and never from a prompt. The Development and QA principals have no secret on the machine; they are named as `run_as` targets, and the orchestrator holds the right to use them. The orchestrator is never a `run_as` identity for generated code. `JobService.submit` already refuses that case, and a Phase 7 test proves it against the workspace (T11).

### Sequence: one approved run

```text
User      UI        API/RunManager        Graph            Gateway/Claude     Watcher     Databricks
 │ upload  │ POST /runs  │ intake (no model) │                 │                 │            │
 │ approve │ POST approve│ approval v1       │                 │                 │            │
 │ start   │ POST start  │ create thread ───►│ authorize       │                 │            │
 │         │             │                   │ plan ──────────►│ (budget check)  │            │
 │         │             │◄── report_scope ──│ reconcile_scope │                 │            │
 │         │             │ provision, Bronze │ verify_sandbox / ingest_bronze ───────────────►│
 │         │             │                   │ generate_development ──────────►│              │
 │         │             │◄── save_notebook (scan) ─┤                          │              │
 │         │             │                   │ generate_independent_qa (sealed manifest)      │
 │         │             │◄── run_notebook ──│ submit_development ─────────────────────────►│ │
 │         │             │                   │ (interrupt: waiting_for_job)    │ poll ──────►│
 │         │             │◄──── job observed (SQLite first) ─────────────────── │            │
 │         │             │ resume thread ───►│ observe_development → submit_qa → observe_qa  │
 │         │             │ evidence verify   │ classify_failure / repair / report             │
 │ signoff │ POST signoff│ per-object signoff (person only)                     │            │
```

### Why this shape

- **One backend, one graph per run.** No swarm, no microservices. The graph adds ordering, interrupts and resumability around the services that already exist.
- **The graph never owns facts.** Every fact (approval, artifact, job, verdict, cost) is written by the run manager into the ledger. Checkpoints record only where the graph is. If the two disagree, the ledger wins (see [state ownership](../../_ENGINEERING_KB/agent-policies/state-ownership-and-reconciliation.md)).
- **The model chooses, guardrails decide.** Claude picks the next permitted tool. The registry and run manager decide whether that call is authorized and possible.

## I. Scenario walkthroughs

Each walkthrough names the nodes in order and the facts that prove the outcome. Node contracts are in [state and routing](state-and-routing.md).

| # | Scenario | Path and proof |
| --- | --- | --- |
| 0 | Claude finds a different scope | `authorize → plan → reconcile_scope`. Planning calls `report_scope([O01, O02, O03])`. `reconcile_scope` compares the list with approval v1, records a `scope_change` event, sets the run to `awaiting_approval` and interrupts back to `authorize`. Ledger shows no `provisioned` event and no job. Re-approval v2 records the change it answers; the graph resumes at `authorize`. Phase 4 already exercises the API half with test events |
| 1 | One-object pilot | Intake gives N = 1; approval needs `allow_dev_slice`. The graph runs the same nodes for one object: one Development and one QA notebook. The report labels it a development slice, not acceptance (T1) |
| 2 | Full flagship run | Four Bronze tables; O01 and O02 run their own branches (Development, then QA) in parallel within caps; four notebook revisions, at least four jobs; each object reaches its own terminal state; roll-up gives the run status (T2, T8) |
| 3 | Correct QA failure | `observe_qa` reads a hash-verified evidence file with a `fail` assertion. The object goes `qa_failed → awaiting_human_decision` in one step (no terminal flicker, fixed in Phase 4). The graph interrupts. No repair node is reachable without a recorded decision (T7) |
| 4 | Development code exception | `observe_development` gets `FAILED` with a stack trace; `classify_failure` (code, not model) says `code_exception`; `repair_development` gets the Development code, the bounded error excerpt and the contract, saves revision r2 with parent r1 and a diff, scans it, and resubmits. The repair round and the job count against their caps (T6) |
| 5 | Invalid scope or approval | Intake errors, N unresolved, N = 3 without authorization, or an expired or stale approval all stop at the API before the graph starts; `authorize` repeats the check on every resume (T3, T4, T9) |
| 6 | Cancel during jobs | The API sets `cancel_requested`; the graph's next step sees it and stops; the run manager sends cancel for each active job; status is `cancellation_pending` until the watcher records `CANCELED` for each; then objects become `cancelled` and the run `cancelled` (T15) |
| 7 | Restart after submit, before response | The `jobs` row exists with `SUBMITTING` and no Databricks run ID. On restart, `reconcile` looks up the run by idempotency key: if found, it attaches the ID and keeps observing; if not, it marks the row `NOT_SUBMITTED` (no cap charge) and the graph may submit again with the next attempt key. No duplicate run either way (T10) |
| 8 | QA manifest violation | Before a QA model call, the context builder writes the manifest and runs the absence check. A Development artifact ID, notebook text or prompt in the request fails the check; the call is not sent; the object is `blocked` with reason `qa_isolation_violation` and the event is recorded (T13) |
| 9 | Tampered evidence | The evidence file hash differs from the exit summary's hash. `evidence.evaluate` returns `qa_error` with reason `hash does not match`; no `qa_passed` is possible; a QA repair may run if rounds remain (T18). Already covered by backend tests on the fake workspace |
| 10 | Budget and caps | Before each model call the gateway reserves the worst-case charge; when the remaining budget cannot cover it, the call is not sent and affected objects become `budget_exhausted`. Job, ingestion and time caps are checked in the job service before submission. Partial evidence stays in the ledger (T9) |

### Illustrative event log (not an executed run)

The lines below show the intended shape. They are invented for illustration, labelled as such, and are not evidence of any run.

```text
ILLUSTRATIVE ONLY
seq kind               object prov   detail
 1  run_created        -      local  instruction stored
 2  run_status         -      local  created → intake_complete
 3  approved           -      local  v1: O01, O02; budget 5.00; 14 jobs
 4  run_status         -      local  intake_complete → approved
 5  graph_started      -      local  thread run-<id>
 6  model_call         -      live   planning; reserved 0.42; est 0.11
 7  tool_call          -      local  planning report_scope [O01, O02] ok
 8  provisioned        -      live   11 statements
 9  ingestion          -      live   attempt 1 succeeded, 4 tables
10  model_call         O01    live   development; est 0.14
11  notebook_scanned   O01    local  development r1 approved
12  qa_input_manifest  O01    local  sha256 …; dev IDs absent: true
13  job_submitted      O01    live   development as development-sp
14  job_state          O01    live   TERMINATED SUCCESS
15  job_submitted      O01    live   qa as qa-sp
16  qa_evidence        O01    live   hash verified; verdict pass
17  object_state       O01    local  qa_running → qa_passed
```

## T1–T18 mapping

| Test | How the design proves it | Where |
| --- | --- | --- |
| T1 one-object slice | Approval flag `allow_dev_slice`; same graph with one object; report label | State and routing; walkthrough 1 |
| T2 flagship | Parallel object branches; real job IDs from the watcher; evidence per object | Walkthrough 2; ledger |
| T3 input flexibility and scope | Intake counts from the workbook; `reconcile_scope` interrupt before any Databricks node | Walkthrough 0; state and routing |
| T4 bad or missing inputs | Intake findings block approval; N unresolved needs confirmation; `request_clarification` tool | Phase 4 tests; tools page |
| T5 source-grain trap | Contract carries source-grain rules; Development prompt topic "validate at source grain before aggregation"; QA assertions at line grain from the contract | Tools and context page |
| T6 recoverable exception | `classify_failure` (deterministic) → `repair_development`, immutable revision, diff, scan, bounded rerun | Budget and security page, failure table |
| T7 genuine QA failure | `awaiting_human_decision` interrupt; no repair edge without a decision; sealed QA revision re-run | State and routing |
| T8 independent objects | Per-object branches; one object's failure does not cancel another; ordered roll-up | State and routing |
| T9 pre-call approval | `authorize` is the entry interrupt; gateway refuses calls without an approval ID and a reservation | Budget page |
| T10 auditability and restart | Ledger links contract, file hash, revision, job, cost and transition; idempotency keys; restart reconcile | Ledger and watcher page |
| T11 least privilege | Run-as checks in code, grants in the readiness checklist, live verification in Phase 6 only after authorization | Budget and security page |
| T12 failure taxonomy | Decision table keyed on failure class; infrastructure never goes to AI repair | Budget and security page |
| T13 QA independence | Manifest and rendered request stored before each QA call; absence check; repair isolation | Tools and QA isolation page |
| T14 idempotency | DOMD-keyed `MERGE` or scoped overwrite in the Development contract; QA grain check; rerun test | Budget and security page, data plane |
| T15 cancellation | `cancellation_pending` until every job is confirmed stopped | Ledger and watcher page |
| T16 evaluator isolation | Knowledge base root fixed to `_ENGINEERING_KB/`; API denies `eval/`; offline evaluator only | Tools page; Phase 4 tests |
| T17 run isolation | Per-run schemas `run_<id>_*`; ingestion replaces within a run only | Data plane |
| T18 evidence integrity | Exit summary plus hash-verified file; anything missing or mismatched is `qa_error` | Data plane; existing backend tests |

## Non-functional limits

| Limit | Value | Source |
| --- | --- | --- |
| Model budget | Configured estimated budget per workflow run | Approval envelope |
| Output tokens per request | Up to 15,000 | Caps |
| Notebook job submissions | 14 per run | Caps |
| Bronze ingestion attempts | 2 per run | Caps |
| Job timeout | 20 minutes | Caps |
| Run elapsed time | 90 minutes | Caps |
| Repair rounds | 2 per failing notebook; 1 scan repair within that | Caps |
| Tool turns per node | 12 model turns per node invocation (proposal) | Tools page |
| Concurrency | One active run per backend; up to two object branches in parallel | State and routing |

## Alternatives considered

| Option | Why not chosen |
| --- | --- |
| One long agent loop with every tool | No safe ordering, no interrupt points, cost and scope drift; hard to prove QA isolation |
| Multi-agent swarm or microservices | More moving parts than a two-object POC needs; harder audit |
| Graph owns state, no ledger | Breaks restart and audit guarantees; facts must survive checkpoint loss |
| Watcher inside graph nodes (long polling) | Blocks a worker for up to 20 minutes per job and loses progress on restart |
| Vector store for retrieval | No demonstrated need; contracts and KB topics are small and structured |
| Multi-provider model abstraction | The POC is Claude-first; an abstraction with one real implementation adds no value |
