# Agent harness: state and routing

Design only. Section B of the Phase 5 prompt. Node names follow the prompt. The LangGraph calls named here (`interrupt`, resume commands, the SQLite checkpointer) must be checked against the approved LangGraph release before Phase 6 code is written; see the [approval checklist](../history/phase-5-approval-checklist.md).

## Order is a safety property

1. **Before the graph.** Deterministic intake, object confirmation and approval are backend services. No model is involved.
2. **Graph entry.** The graph is created only by `POST /api/runs/{id}/start` on an `approved` run. Its entry node `authorize` repeats the approval check every time the graph enters or resumes.
3. **Approval first.** Every node that can call Claude is reachable only through `authorize`:
   - `plan` and `resolve_contract`;
   - the generation nodes;
   - `classify_failure` (explanation only);
   - the repair nodes;
   - `report`.
4. **Scope second.** `reconcile_scope` runs immediately after `plan`, before `verify_sandbox` or any Databricks node. Any difference interrupts back to `authorize`.

## Topology

```text
                         ┌──────────────┐
            start ──────►│  authorize   │◄─────────────── re-approval (scope / cap / privilege)
                         └──────┬───────┘
                                │ approval current
                         ┌──────▼───────┐
                         │     plan     │  Claude (planning role)
                         └──────┬───────┘
                         ┌──────▼───────┐   differs
                         │reconcile_scope├──────────► interrupt: awaiting_approval ─► authorize
                         └──────┬───────┘
                                │ same
                         ┌──────▼───────┐
                         │resolve_contract│ per object; ambiguity ─► awaiting_clarification (interrupt)
                         └──────┬───────┘
                         ┌──────▼───────┐   ┌──────────────┐
                         │verify_sandbox├──►│ ingest_bronze │  deterministic, orchestrator
                         └──────────────┘   └──────┬───────┘
                 ┌─────────────── fan out per approved object (max 2 parallel) ──────────────┐
                 ▼                                                                          ▼
     generate_development                                                     generate_independent_qa
     (Development context)                                                    (sealed QA manifest)
                 └──────────────► scan_artifacts (both revisions scanned) ◄─────────────────┘
                                         │ approved        │ rejected (1 scan repair max)
                                         │                 └─► repair_development / repair_qa
                                  submit_development
                                         │  interrupt: waiting_for_job (watcher resumes)
                                  observe_development ──fail──► classify_failure
                                         │ success                    │
                                     submit_qa                        ├─ infrastructure → blocked (retry once if transient)
                                         │ interrupt: waiting_for_job ├─ code_exception → repair_development (≤2)
                                     observe_qa                       ├─ timeout → see failure table
                                         │                            └─ budget/cap → budget_exhausted
                 ┌───────────────────────┼─────────────────────┐
             qa_passed               qa_error               qa_failed
                 │              classify_failure        awaiting_human_decision (interrupt)
                 │              → repair_qa (≤2)          ├─ accept finding → qa_failed (terminal)
                 │                                        ├─ reject the assertion → recorded; QA unchanged;
                 │                                        │   object stays qa_failed; person may clarify contract
                 │                                        └─ authorize Development change → repair_development
                 │                                             (decision as input) → same sealed QA revision
                 └────────────────────────► join objects ─► report (Claude, reporting role) ─► END
 cancel: any node checks `cancel_requested` before acting ─► cancel ─► END (status from roll-up)
```

### Parallelism and fairness

- **Fan-out.** The graph fans out per approved object after Bronze is loaded. At most two object branches run at once, and the POC scope is two objects.
- **Shared limits.** The job cap and the model budget are shared. Before each chargeable step a branch takes a reservation:
  - **Model:** the worst-case charge for the next call.
  - **Jobs:** one submission slot.
- **Fair use.** The scheduler grants reservations so that one object cannot spend another object's protected share. With N objects in flight, an object may not reserve more than `remaining - (N - 1) × minimum_completion_reserve`. The minimum completion reserve is the cheapest path to a verdict: one QA generation call plus one Development and one QA job.
- **Dependencies.** In the flagship, O01 and O02 read only Bronze. If a future object depended on another object's curated table, the contract would mark the dependency and that branch would wait for the other object's `dev_succeeded`. The POC rejects that case at planning (reported as `dependencies_changed`).

## Graph state (checkpoint)

Checkpoint state holds references and bounded summaries only. Raw CSVs, full logs, notebook text, credentials and model reasoning never enter it.

```python
# Illustrative schema, not executable harness code.
class RunState(TypedDict):
    run_id: str
    approval_version: int            # must equal the ledger's current approval version
    phase: Literal["authorize", "plan", "sandbox", "objects", "report", "done"]
    cancel_seen: bool
    objects: dict[str, ObjectBranch] # keyed by approved object ID
    budget_reservation_id: str | None
    last_event_seq: int              # ledger position this state was derived from

class ObjectBranch(TypedDict):
    object_id: str
    contract_artifact_id: str | None
    dev_revision_id: str | None      # current Development artifact
    qa_revision_id: str | None       # sealed QA artifact
    qa_manifest_id: str | None
    pending_submission_id: str | None
    last_failure_class: str | None
    last_failure_excerpt_id: str | None  # artifact holding the bounded error excerpt
    human_decision_id: int | None
    summary: str                     # ≤ 1,000 characters, written by code, not the model
```

Each node reads facts from the ledger by ID and writes facts through the run manager. The checkpoint stores the IDs it needs to continue.

## Node contracts

Node identity is the backend process. Databricks actions run as the orchestrator; generated notebooks run as Development or QA. Models act only through the tools listed.

| Node | Reads | Writes (via run manager) | Tools offered | Pre-conditions | Idempotency key | Retries | Ends with |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `authorize` | run, current approval | `graph_resumed` event | none | Approval present, unexpired, fingerprint matches, status allows | `run:approval_version` | none | continue, or interrupt `awaiting_approval` |
| `plan` | intake report, contracts list | model call, `report_scope` record | `get_object_contract`, `get_bronze_schema`*, `search_knowledge`, `get_knowledge_page`, `report_scope`, `request_clarification`, `get_run_summary` | `authorize` passed | `run:plan:approval_version` | 1 on transient gateway error | `report_scope` recorded |
| `reconcile_scope` | approval object IDs, reported scope | `scope_change` event and status | none | `report_scope` present | `run:scope:approval_version` | none | continue, or interrupt to `authorize` |
| `resolve_contract` | DOMD, answered clarifications | contract artifact | none; ambiguity comes from `plan` or generation via `request_clarification` | object in scope | content hash | none | continue, or interrupt `awaiting_clarification` |
| `verify_sandbox` | adapter status, grants checklist | `sandbox_verified` event | none | live authorization if live | `run:sandbox` | 1 transient | continue, or `blocked` |
| `ingest_bronze` | uploads | ingestion record | none | sandbox verified | `run:ingest:attempt` | within 2 attempts | continue, or `blocked`/cap |
| `generate_development` | contract, Bronze schema, Development KB scope | Development artifact r1 and request record | `get_object_contract`, `get_bronze_schema`, knowledge tools, `save_notebook`, `request_clarification` | contract ready; budget reservation | `run:obj:dev:gen:n` | gateway retries only | `save_notebook` returned an approved scan |
| `generate_independent_qa` | sealed manifest only | QA manifest, rendered request, QA artifact | same as Development, but QA-retrievable KB only | manifest absence check passed | `run:obj:qa:gen:manifest_sha` | gateway retries only | QA revision sealed |
| `scan_artifacts` | revisions | scan rows | none (scan is inside `save_notebook`; this node checks both revisions are approved) | both saved | revision hash | none | continue, or scan repair |
| `submit_development` | approved revision | job row, `job_submitted` | none (deterministic) | Development revision approved; caps | `run:obj:development:sha16:attempt` | none here; resubmission only via restart reconcile | interrupt `waiting_for_job` |
| `observe_development` | job observation from the watcher | object state | none | job terminal in the ledger | submission ID | none | success, or `classify_failure` |
| `submit_qa` | sealed QA revision, last successful Development job | job row | none | `dev_succeeded`; caps | `run:obj:qa:sha16:attempt` | none | interrupt `waiting_for_job` |
| `observe_qa` | job, evidence file | evidence row, object state | none | job terminal | submission ID | none | `qa_passed`, `qa_error` or `awaiting_human_decision` |
| `classify_failure` | job error, scan findings | failure class on the job row | none (deterministic code). Claude may write a short explanation for the report only, never the class | failure recorded | submission ID | none | route by class |
| `repair_development` | Development code, error excerpt, contract, optional human decision | new revision, diff, repair round | `get_notebook` (Development only), `get_job_result`, contract and knowledge tools, `save_notebook` | rounds left; budget; not a `qa_failed` without a decision | `run:obj:dev:repair:round` | none | new revision scanned, then `submit_development` |
| `repair_qa` | QA code, QA error, QA manifest | new QA revision, new manifest | `get_notebook` (QA only), `get_job_result`, `get_qa_evidence`, QA knowledge tools, `save_notebook` | rounds left; failure is `qa_error`, never `qa_failed` | `run:obj:qa:repair:round` | none | new sealed QA revision |
| `awaiting_clarification` | open questions | none | none | question open | clarification ID | n/a | resume on answer |
| `awaiting_human_decision` | evidence, failing assertions | decision row | none | `qa_failed` recorded | object and evidence ID | n/a | resume on decision |
| `cancel` | cancel flag | cancel requests, states | none | cancel requested | run | n/a | END after confirmation |
| `report` | ledger summary | report artifact | `get_run_summary`, `get_job_result`, `get_qa_evidence`, knowledge tools | all objects terminal or waiting | `run:report:last_event_seq` | 1 transient | END |

\* `get_bronze_schema` is available to planning only after Bronze is loaded; before that it returns `not_found`, which planning treats as normal.

### The human-approved Development change (path c)

1. **Decision.** In `awaiting_human_decision`, the person picks **authorize a Development change** and adds notes. The API records a `human_decisions` row.
2. **Repair with that decision.** The graph resumes into `repair_development` with that row's ID as an input. The repair prompt shows the person's decision and notes, the Development code, the contract and the failing assertion's *description and rule reference*. It never shows the QA code or the expected values. The round counts against the Development repair bound and the next job counts against the job cap.
3. **Re-run the same QA.** After the new Development revision succeeds, `submit_qa` runs the **same sealed QA revision**. The QA artifact is not regenerated.
4. **Other choices.**
   - **Reject the assertion:** the person records that the assertion is wrong. QA is not edited automatically, and the object stays `qa_failed`. A person who wants QA regenerated uses **clarify the contract**, which records a clarification and regenerates QA from a new manifest.

## Run status and roll-up

Object states are the 21 states of spec §10E, already in `states.py`. The run status comes from the ordered roll-up in `states.roll_up`:

1. cancellation;
2. any object still progressing;
3. cap stop;
4. waiting for clarification;
5. waiting for a human decision;
6. success;
7. partial success;
8. blocked;
9. failed.

The graph never sets a run status directly. It changes object states through the run manager, and the roll-up follows.

Two additions for Phase 6:

- **Waiting objects during the agent phase.** When the run is in the agent phase and an object is waiting, the run status follows the roll-up (`awaiting_clarification` or `awaiting_human_decision`). In Phase 4 the run stayed `awaiting_agent_phase`, a known limit noted in the integration report.
- **Graph entry.** `approved → running` happens in `authorize` on the graph's first entry, not in the API.

Signoff stays separate from technical state. Only a person records it, and it never changes object state.

## Interrupts and resume

| Interrupt | Raised by | Resumed by |
| --- | --- | --- |
| `awaiting_approval` | `authorize`, `reconcile_scope`, stale or expired approval | `POST approve` then `POST start` |
| `awaiting_clarification` | `request_clarification` tool | `POST .../clarifications/{id}/answer` once no question is open |
| `waiting_for_job` | `submit_development`, `submit_qa` | the watcher recording a terminal job, then the resume dispatcher |
| `awaiting_human_decision` | `observe_qa` on `qa_failed` | `POST .../decision` |
| `cancel` | any node seeing the cancel flag | none; the graph ends |

On every resume, the graph reloads its facts from the ledger (approval version, object states, job rows) before acting. A mismatch between the checkpoint and the ledger favours the ledger. For example, if the ledger shows a job already observed as terminal, the graph routes to `observe_*` instead of resubmitting.
