# Run ledger, job watcher and recovery

Design only. Section C of the Phase 5 prompt. This builds on the Phase 4 ledger: WAL mode, a 15-second busy timeout, short `BEGIN IMMEDIATE` transactions, and event provenance. A two-process write test already passes.

## Facts versus position

- **`ledger.sqlite`: recorded facts.** Approvals, inputs and hashes, artifacts, scans, jobs and observations, evidence, model usage, states, decisions, signoff and events. The UI, the report and restart recovery read only this.
- **`checkpoints.sqlite`: graph position.** Owned by the LangGraph SQLite checkpointer. It holds `RunState` (references and short summaries) for each thread, with one thread per run.

**Why a separate file:**

- The checkpointer manages its own schema and write pattern: frequent writes of whole state blobs.
- Keeping it apart keeps the facts database small, plainly structured, and free of library-owned tables that change between releases.
- Checkpoints can be deleted, for example after a library upgrade, without touching facts. The graph then resumes from facts at the last safe node.
- A slow or locked checkpoint write cannot delay a fact write.

**The cost:** there is no single transaction across both files. The design accepts this because every node is idempotent against the ledger (see recovery below).

## Ledger records

Most tables exist today; additions for Phase 6 are marked **new**.

| Record | Table and key fields | Notes |
| --- | --- | --- |
| Run | `runs`: `run_id`, `status`, `scope`, `n_objects`, `intake_json`, `approval_json`, `stop_reason` | Exists |
| Status history | `run_transitions`, `object_transitions` | Exists |
| Approvals | `approvals`: `version`, `kind`, `envelope_json`, `fingerprint`, `at`, `approved_by` | Exists since Phase 4; envelope includes `expires_at` |
| Discovered and confirmed objects | `intake_json.objects`, `intake_json.confirmed_objects`, `objects` rows | Exists |
| Planning's reported scope | **new** `scope_reports`: `run_id`, `approval_version`, `object_ids`, `dependencies_changed`, `at` | Written by the `report_scope` tool |
| Per-run schemas | `approval_json.schemas`, `provisioned` event | Exists |
| Input hashes | `artifacts` (type `upload`) with SHA-256; intake report | Exists |
| Artifact revisions | `artifacts`: `artifact_id`, `type`, `sha256`, `parent_id`, `produced_by`, `meta_json` | Exists; immutable files, read with a re-hash |
| Diffs | `artifacts` (type `diff`), parent and child IDs in `meta_json` | Type exists; writing it on repair is new |
| QA input manifests | `artifacts` (type `qa_input_manifest`) plus `rendered_request` | Types exist; the writer is new (see QA isolation) |
| Scans | `scans`: `artifact_id`, `verdict`, `findings_json` | Exists |
| Object state events | `events` (`object_state`) plus `object_transitions` | Exists |
| Job submissions | `jobs`: `submission_id`, `idempotency_key` (unique), `databricks_run_id`, `run_as`, `state`, `result_state`, `failure_class`, `attempt` | Exists |
| Job observations | **new** `job_observations`: `submission_id`, `observed_at`, `state`, `result_state`, `error_excerpt`, `observer` | Append-only history; `jobs` keeps the latest |
| QA evidence | `qa_evidence`: claimed and actual hash, verdict, outcome, assertions | Exists (assertions since Phase 4) |
| Model usage and cost | `model_calls`, plus **new** columns `request_id`, `model`, `role`, `object_id`, `reservation`, `stop_reason`, `truncated` | Table exists; columns are new |
| Budget reservations | **new** `budget_reservations`: `id`, `run_id`, `object_id`, `amount`, `state` (`held`, `settled`, `released`), `call_id` | Pre-call worst-case holds |
| Caps | `approval_json.caps`; job count from `jobs`; ingestion attempts from `ingestions` | Exists |
| Human decisions | `human_decisions` | Exists since Phase 4 |
| Signoff | `objects.signoff*` plus `signoff` events | Exists |
| Graph link | **new** `graph_threads`: `run_id`, `thread_id`, `checkpoint_ns`, `last_node`, `last_event_seq`, `updated_at` | Lets the dispatcher find a run's thread |

## Processes and write ownership

| Process | Runs | Writes |
| --- | --- | --- |
| **API process** (`python -m dbxauto`) | FastAPI, the run manager and the graph executor. One worker thread per active run, at most one active run at a time in the POC | Everything except job observations: runs, approvals, objects, artifacts, scans, `jobs` inserts and submission updates, evidence, model calls, reservations, decisions, signoff, events. Also `checkpoints.sqlite` |
| **Watcher process** (`python -m dbxauto.watcher`, new) | Polling loop | Only `job_observations`, the observation columns of `jobs` (`state`, `result_state`, `exit_value`, `error`, `finished_at`), and `job_state` events with provenance `live` (or `mock` on the fake adapter). It never changes object or run state and never verifies evidence |

**Why a separate watcher process:**

- It keeps observing while the API restarts.
- It never holds a graph worker for up to 20 minutes.
- Its writes are narrow, so concurrency is easy to reason about.

The Phase 4 concurrency test is the model for this pair.

**Transactions.** Every write is a single autocommit statement or a short `BEGIN IMMEDIATE` block: for example, an observation row together with the `jobs` update and its event. There is no network call inside a transaction. The busy timeout makes a second writer wait instead of failing.

### How the watcher signals the graph

```text
watcher:   poll active jobs (jobs.state != TERMINATED) every 10 s, back off to 30 s when idle
           for each changed job: BEGIN IMMEDIATE; insert job_observations; update jobs; insert job_state event; COMMIT
API:       resume dispatcher (async task) tails events with kind = 'job_state' and state = 'TERMINATED'
           finds the run's thread in graph_threads; if the thread's interrupt is waiting_for_job
           for that submission, it resumes the graph with {"submission_id": ...}
graph:     observe_* reads the job row (fact), applies the result through the run manager
           (evidence verification and object state are written by the API process only)
```

The dispatcher keys off the ledger, so a lost signal is recovered by the startup sweep. The watcher needs no IPC channel beyond SQLite.

## Restart and reconciliation

On API startup (`reconcile_on_startup`, which exists for the Phase 4 path and is extended here):

1. **Jobs without a run ID.** For each run in `running` or `cancellation_pending`, take every `jobs` row in `SUBMITTING` without a Databricks run ID and look it up by idempotency key, as `JobService.reconcile` already does:
   - **Found:** attach the run ID and keep observing.
   - **Not found:** mark the row `NOT_SUBMITTED`. It does not count against the cap, and the next attempt gets a new key.
2. **Active jobs.** Poll each active job once. A terminal result observed earlier is never overwritten by a later "not found" answer. `TERMINATED` rows are skipped.
3. **Threads.** For each run with a thread, compare the checkpoint's `last_event_seq` and pending submission with the ledger:
   - **Job already terminal:** resume into `observe_*`.
   - **Job still active:** leave the thread waiting.
   - **Cancel requested:** route to `cancel`.
4. **Watcher restart.** It needs no recovery. It derives its work list from the ledger every cycle.

**Double submission is prevented in three layers:**

- the unique idempotency key in `jobs`;
- the Databricks idempotency token on submit, whose exact field and retention window are UNVERIFIED (see the checklist);
- a submit node that runs only when no non-terminal or successful job exists for the same revision.

## Cancellation

1. **Request.** `POST cancel` sets `stop_reason = cancel_requested` in one transaction and records the event.
2. **Graph.** The graph checks the flag at the start of every node and before every tool call that is chargeable or writes. It routes to `cancel`, and no new submission or model call starts.
3. **Cancel requests.** The run manager sends cancel for every active job as the orchestrator and records what was sent. If no job was active, it says so and sends nothing, as in Phase 4.
4. **Pending.** The run is `cancellation_pending` until the watcher has recorded a terminal state for every job that was active.
5. **Confirmed.** Non-terminal objects become `cancelled` (without a roll-up between objects, fixed in Phase 4), then the run becomes `cancelled`.
6. **Watcher's job.** The watcher keeps polling cancelled jobs until Databricks reports them terminal. A job that finishes successfully before the cancel lands keeps its true result; the record is not rewritten.

## Retention

- **Facts** are kept for the life of the local data folder.
- **Events** are notifications, bounded per run as in Phase 4. Clients get a `reset` event when older events have been pruned.
- **Checkpoints** for terminal runs may be deleted after the report is written.
- **Per-run Databricks schemas** follow the retention policy in the knowledge base. Nothing is dropped automatically in the POC.
