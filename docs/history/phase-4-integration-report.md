# Phase 4 integration report

The React UI now talks to the local FastAPI backend. Claude, LangGraph and real Databricks are not connected. The backend's fake workspace stands in for Databricks, and every result it produces is labelled `mock`. The in-browser mock from Phase 3 is still available for interface review (`VITE_API_MODE=mock`, set on the command line).

## What changed

**Backend** (`app/backend/dbxauto/`)

- **Safe start.** `POST /api/runs/{run_id}/start` runs the steps Phase 4 allows, in order:
  1. Re-runs the deterministic intake and checks the files still match the approval.
  2. Reads adapter configuration; this creates nothing.
  3. Provisions per-run schemas and loads Bronze, on the fake workspace only. With a live adapter, these two steps report `NOT_CONFIGURED` and are skipped.

  The run then stops in `awaiting_agent_phase`. The notebook, job and step-wise harness endpoints answer `501 NOT_IMPLEMENTED_AGENT_PHASE`.
- **Approvals.** Approvals are versioned records. Each one captures:
  - the object IDs;
  - the model budget;
  - the proposed caps;
  - the compute profile;
  - the per-run schema names;
  - the three identities, marked `UNVERIFIED`;
  - an expiry time;
  - a fingerprint of the settings it covers.

  Start is refused and the run goes back to `awaiting_approval` when the approval has expired, when the caps, identities, catalog or compute profile have changed, or when the uploaded inputs no longer match.
- **Scope change and re-approval.** A scope change sends the run back to `awaiting_approval`. The re-approval records the change it answers, and objects that were dropped become `skipped`.
- **Test events.** Labelled test events (provenance `test`, fake workspace only) raise a clarification or a scope change. They stand in for Claude until it is connected.
- **Human decisions.** Decisions on a genuine QA failure are recorded. A real failure now goes from `qa_failed` to `awaiting_human_decision` without the run briefly showing a terminal status. Cancellation likewise cancels every object before the run reports `cancelled`.
- **Cancel.** Cancel reports what was actually sent: nothing when no job was active, or a request to the fake workspace. `cancel/confirm` re-checks until Databricks confirms.
- **Restart reconcile.** On startup, the backend re-observes active jobs. Jobs the adapter no longer knows block their object. Runs interrupted mid-start go back to `approved`, and pending cancellations are settled.
- **Uploads.** Upload names are reduced to safe basenames. `eval/` names, `..`, hidden files and duplicates are refused. There are size and count limits, a run-creation rate limit, and per-file SHA-256 values in the response.
- **eval/ denial.** Middleware denies any request whose path or query points into `eval/` or uses `..`, even after double URL-decoding.
- **Errors.** All errors use the structured `code` and `message` format.
- **Provenance.** Every event carries a provenance value: `local`, `mock`, `live` or `test`.
- **Evidence.** QA evidence now returns its assertions, a hash status and its provenance.

**SQLite concurrency.** The ledger runs in WAL mode with `synchronous=NORMAL` and a 15-second `busy_timeout`:

- Single statements autocommit.
- Multi-statement updates, such as a status change with its transition row and event, run in short `BEGIN IMMEDIATE` transactions. These take the write lock up front, so two writers queue rather than deadlock.
- Reads hold the connection lock until rows are fetched.

A test runs a second OS process standing in for the job watcher. It writes 300 events while two API threads write 120 signoffs. All 420 rows land with unique, ordered sequence numbers, and no "database is locked" error occurs.

**Event stream.** Events are read from SQLite, never from browser state.

- **Resume:** the stream resumes after `Last-Event-ID` or `after` and replays in `seq` order.
- **Backpressure:** it reads in batches of 200.
- **Heartbeat:** it sends a heartbeat comment every 15 idle seconds.
- **Retention:** if older events have been pruned, it sends a `reset` event so the client reloads. Retention is bounded per run. Events are notifications; the facts stay in the run, object, job, transition and approval tables.
- **End:** the stream sends `end` once a terminal run is drained.
- **Duplicates:** the client drops duplicates by `seq`.

**Frontend** (`app/frontend/src/`)

- `HttpApi` implements the same `Api` interface as the mock. It handles upload progress through XMLHttpRequest, the structured errors with an action per code, and Server-Sent Events with a "reconnecting" indicator.
- New screens:
  - a start panel;
  - an agent-phase panel that lists each safe step with its provenance;
  - a connections card showing `MOCK`, `NOT_CONFIGURED` and `UNVERIFIED`;
  - a test-event drawer;
  - a history panel with approval versions and their expiry;
  - cancel with pending and confirmed states and the adapter's note;
  - provenance badges on every timeline event.

API reference: [agentic entry APIs](../api/agentic-entry-apis.md).

## Commands and results

```text
$ .venv/bin/python -m pytest            # repository root
178 passed in 6.04s                      # 147 earlier tests (3 updated) + 31 new Phase 4 tests

$ cd app/frontend && npx tsc -b
(no output, exit 0)

$ npx vite build
dist/assets/index-*.css     8.82 kB
dist/assets/index-*.js    417.87 kB
built

$ npx vitest run
Test Files  3 passed (3)
     Tests  25 passed (25)               # 19 mock UI tests, 5 HttpApi tests, 1 UI test against the real backend
```

Three earlier backend tests were updated because the behaviour changed on purpose:

- `test_full_flow_over_http` enables the agent phase for its step-wise calls.
- A real QA failure now ends in `awaiting_human_decision`, and accepting it gives `qa_failed`.
- The old "every event is synthetic" test now checks provenance.

The UI test in `src/test/integration.test.tsx` starts the backend on a free port with a throwaway data folder. It renders the app with `HttpApi` and walks through these steps:

1. Upload the flagship bundle.
2. Check intake (N = 2, four sources).
3. Approve.
4. Run the safe start.
5. Raise a test clarification and answer it.
6. Send a test scope change.
7. Re-approve.
8. Start again, which repeats nothing.
9. Cancel.

It then checks through the API that no job and no model call exist.

## Scenario coverage

| Scenario | Test |
| --- | --- |
| No paid model call during intake | `test_intake_makes_no_model_call_and_reports_adapters` |
| No agent before Phase 6; start stops at `awaiting_agent_phase` | `test_start_stops_at_awaiting_agent_phase_without_jobs`, `test_agent_endpoints_are_not_implemented_yet` |
| Four flagship sources and five alternate sources | `test_source_count_follows_the_workbook` |
| N unresolved, N = 1, N = 3 | `test_unresolved_n_needs_confirmation`, `test_one_and_three_objects_need_their_own_authorization` |
| Re-approval on scope, cap or expiry change | `test_scope_change_needs_reapproval_and_records_both`, `test_changed_caps_or_expired_approval_block_start` |
| SSE reconnect and ordering | `test_sse_replays_in_order_and_resumes_after_last_event_id`, HttpApi stream test |
| Cancellation pending and confirmed | `test_cancel_stays_pending_until_the_adapter_confirms`, `test_cancel_with_no_active_job_says_nothing_was_sent` |
| `qa_failed` versus `qa_error` | `test_evidence_separates_a_real_failure_from_a_qa_error` |
| Signoff persistence | `test_signoff_persists_across_restart` |
| Cross-run isolation | `test_events_from_two_runs_never_mix` |
| `eval/` denial | `test_unsafe_upload_names_are_refused`, `test_eval_paths_are_denied` |
| No fake job IDs | the start test asserts an empty job list and no job events |
| Clarification and re-approval records persist | `test_clarification_test_event_and_answer_persist`, the scope-change test (both read back after a restart) |
| SQLite concurrency | `test_api_and_a_second_process_write_without_lost_updates` |
| Restart reconciliation | `test_restart_reconciles_interrupted_runs_and_lost_jobs` |
| Upload limits and rate limit | `test_upload_limits`, `test_run_creation_is_rate_limited` |

## Browser smoke test

The smoke test used Chromium (Playwright, provided by the machine and not a project dependency). It drove the built UI through `vite preview`, which proxies `/api` to the backend on the fake workspace with a temporary data folder. The script is `app/frontend/scripts/smoke.mjs`. In the trace below, each line is labelled by provenance: `[local]` for backend computation, `mock` for the fake workspace, `TEST EVENT` for labelled test events, and `[ui]` for browser checks. Times are removed.

```text
[ui] banner: SYNTHETIC WORKSPACE (backend fake Databricks)
[local] intake: N = 2, sources = 4
[start] Re-run the free intake check ok deterministic intake re-run; inputs match the approval
[start] Read adapter configuration MOCK adapter configuration read; nothing was created
[start] Create per-run schemas MOCK fake workspace per-run schemas and volumes created in the fake workspace
[start] Load raw sources into Bronze MOCK fake workspace 4 raw-string tables loaded into the fake workspace
[test] clarification panel shown for a labelled test event
[local] cancel: no Databricks job was active, so no cancel request was sent
[event] Run created local
[event] Run Created → Intake complete local
[event] Run approved local
[event] Run Intake complete → Approved, not started local
[event] Run Approved, not started → Running local
[event] Safe start, intake: ok. deterministic intake re-run; inputs match the approval local
[event] Safe start, adapter_check: MOCK. adapter configuration read; nothing was created local
[event] Sandbox provisioned (11 statements) mock
[event] Safe start, provisioning: MOCK. per-run schemas and volumes created in the fake workspace mock
[event] Bronze ingestion attempt 1: succeeded, 4 table(s) mock
[event] Safe start, bronze: MOCK. 4 raw-string tables loaded into the fake workspace mock
[event] Safe checks finished; waiting for the agent phase. No notebook or job has started local
[event] Run Running → Waiting for agent phase local
[event] O01 Pending → Contract ready: contract under review TEST EVENT
[event] O01 Contract ready → Awaiting clarification: [TEST EVENT] Which date should age be calculated from? TEST EVENT
[event] O01 Clarification requested: [TEST EVENT] Which date should age be calculated from? TEST EVENT
[event] O01 Contract resolved local
[event] O01 Awaiting clarification → Contract ready: clarification answered local
[event] O01 Clarification answered local
[event] Cancellation requested local
[event] Run Waiting for agent phase → Cancelling local
[event] O01 Contract ready → Cancelled: run cancelled local
[event] O02 Pending → Cancelled: run cancelled local
[event] Run Cancelling → Cancelled local
[ui] console errors: 0
```

Screenshots taken in the same run:

- [Intake](phase-4/1-intake.png)
- [Waiting for the agent phase](phase-4/2-awaiting-agent-phase.png)
- [Test clarification](phase-4/3-test-clarification.png)

## Limits

- Nothing here touched real Databricks or Claude. Every `MOCK` result comes from the fake workspace, and the identities and privileges remain `UNVERIFIED`.
- While a run is in `awaiting_agent_phase`, a test clarification changes the object's state but not the run status. The agent phase will add a run-level roll-up for waiting objects.
- No lint script exists for the frontend; type checking is the static check.
