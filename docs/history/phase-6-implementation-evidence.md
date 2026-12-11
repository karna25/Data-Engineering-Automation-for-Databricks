# Phase 6 implementation evidence: Claude + LangGraph harness

**Status:** implemented and tested **offline only**. Claude was replaced by a scripted test double and Databricks by the built-in fake workspace. **Live pilot: NOT RUN.** No paid Claude call was made, and no Databricks workspace was contacted.

## What was built

The harness is one controlled workflow with logical roles. Two checkpointed LangGraph graphs share one SQLite checkpointer (`<data_dir>/checkpoints.sqlite`). The checkpointer is a separate file from the factual ledger (`ledger.sqlite`).

| Graph | Thread | Nodes |
| --- | --- | --- |
| Run graph | one per run (`<run_id>`) | `authorize` → `plan` → `reconcile_scope` → `sandbox` → `objects` → `report` |
| Object graph | one per approved object (`<run_id>:<object_id>`) | `contract` → `generate_development` → `generate_qa` → `submit_development` → `observe_development` → `submit_qa` → `observe_qa`, plus `repair_development`, `repair_qa` and `human_decision` |

### How the graphs behave

- **Waiting.** A node that waits records what it waits for in `graph_threads` (approval, objects, job, clarification or decision), then calls `interrupt`.
- **Resuming.** `Harness.advance(run_id)` resumes a waiting node only when the ledger shows the condition is met. Waiting nodes are re-entrant: each one checks its condition again on resume.
- **Approval first.** `authorize` is the run graph's entry. No node that calls Claude is reachable until a current approval envelope exists in SQLite. The model gateway checks again before every call.
- **Scope before Databricks.** Planning only *records* its object list. The `report_scope` tool now writes `scope_reports` and changes no state. `reconcile_scope` then compares that list with the approval. Any difference sends the run back to `awaiting_approval` and to the `authorize` interrupt. That happens before `sandbox`, which is where provisioning and the Bronze load take place.
- **Deterministic submission.** Generation and repair roles are never offered `run_notebook`. The graph submits the scanned revision itself. Import is refused unless the imported bytes hash to the scanned revision.
- **Watcher outside the graph.** `dbxauto/watcher.py` writes only job observations: the `jobs` observation columns, `job_observations` rows and `job_state` events. The `observe_*` node applies a terminal result exactly once (`jobs.applied_at`). With the fake workspace the harness polls inline. Against live Databricks, the watcher runs as `python -m dbxauto.watcher`, which exits with `BLOCKED_LIVE` until live access is authorized.
- **Failure classes are set by code** (`classify_failure`):
  - Infrastructure and permission failures, and timeouts (OQ-11), become `blocked`, with no AI repair.
  - A code exception and a QA evidence error are repairable.
  - A scan rejection gets at most one targeted fix, and a second rejection is terminal.
  - A real QA assertion failure goes to a person and is never repaired automatically.
- **Repairs.** At most 2 rounds per notebook, including the scan fix. Each repair patches the failing revision: the harness binds `parent_artifact_id`. An immutable `diff` artifact records the lines kept. Development repair sees only Development code, the error and the contract. QA repair sees only QA code, the error and the QA envelope.
- **Human decisions** on a real QA failure:
  - `accept_finding` → `qa_failed`.
  - `reject_assertion` (new) → `qa_failed`. QA is not edited.
  - `request_development_change` uses a repair round and goes through `repair_development` with the recorded decision. It then reruns **the same sealed QA revision**.
  - `clarify_contract` records the clarification and regenerates QA from a new manifest. Development is unchanged.
- **QA isolation.** Before **every** QA-role model call, the harness stores the exact rendered request and a QA input manifest. It then checks that no Development artifact ID, hash or source passage is present (`qa_isolation.py`). A failed check refuses the call: nothing is sent and nothing is spent.
- **Model gateway** (`model_gateway.py`):
  - **Model.** `claude-opus-5-5` at effort `medium`.
  - **Tools.** Every tool is sent with `strict: true` and `tool_choice: auto`, because forced tool choice is rejected on this model.
  - **Pre-call check.** Counts input tokens. Computes the worst case (input × input price + `max_tokens` × output price). Keeps a protected reserve for the other unfinished objects. Lowers `max_tokens` when needed, and otherwise refuses.
  - **Reservations.** Holds a reservation during the call and settles it from the usage block.
  - **Truncation and refusal.** `max_tokens` and `refusal` stop reasons stop the node truthfully. A truncated tool call is never executed.
  - **No paid calls by default.** `AnthropicTransport` cannot be constructed unless `DBXAUTO_PAID_CALLS=true`.
- **Report.** A `run_report` artifact holds deterministic facts from the ledger and a separate narrative. The facts cover:
  - input hashes, every notebook revision and parent, and every job with ID and run-as;
  - QA evidence hashes and model calls;
  - MOCK or LIVE labels, and outstanding decisions and signoffs.

  The narrative is a model summary of those facts and is labelled with its provenance. It is never evidence.

## Modified and new files

| File | Change |
| --- | --- |
| `app/backend/dbxauto/harness.py` | **New.** Run and object graphs, the bounded tool loop (`run_role`, at most 12 turns), failure classification, repair bounds and diffs, the report and the driver (`advance`) |
| `app/backend/dbxauto/watcher.py` | **New.** Observation-only job watcher; inert live entry point |
| `app/backend/dbxauto/model_gateway.py` | **New.** Approval gate, pre-call worst-case hold, usage accounting, truncation and refusal handling, transport protocol |
| `app/backend/dbxauto/qa_isolation.py` | **New.** QA envelope types, manifest, Development-absence check on the system prompt and user-role text |
| `app/backend/dbxauto/prompts.py` | **New.** Compact role prompts (planning, development, qa, development_repair, qa_repair, reporting) |
| `app/backend/dbxauto/runs.py` | `submit_notebook` (submit without waiting); idempotent `apply_job_result`; timeout → `blocked`; `record_scope_report` and `latest_scope_report`; `reject_assertion`; a Development change uses a repair round and is refused at the bound; `clarify_contract` records the clarification; agent-phase start hands over to the harness or refuses with `BLOCKED_LIVE`; model status in `adapter_status` |
| `app/backend/dbxauto/api.py` | Harness dispatcher (a background thread, or synchronous in tests); resumes on start, re-approval, answer, decision and cancel; `GET /api/runs/{id}/graph`; `reject_assertion`; `BLOCKED_LIVE` → 503 |
| `app/backend/dbxauto/ledger.py` | Tables `budget_reservations`, `scope_reports`, `graph_threads`, `job_observations`; new `model_calls` columns; `jobs.applied_at` |
| `app/backend/dbxauto/jobs.py` | `poll` records a `job_observations` row on each state change |
| `app/backend/dbxauto/tools.py` | `report_scope` records only; `tool_call` events carry provenance `local` |
| `app/backend/dbxauto/artifacts.py` | Artifact type `run_report` |
| `app/backend/dbxauto/config.py` | Model ID, effort, paid-calls switch (off by default), turn limit, minimum useful output, price table with version |
| `pyproject.toml`, `constraints.txt` | Approved pins: `langgraph==1.3.2`, `langgraph-checkpoint-sqlite==3.2.0`, `anthropic==2.20.0`, `databricks-sdk==0.175.0` (live extra); full tested set in `constraints.txt` |
| `app/frontend/src/components/Decisions.tsx`, `types.ts`, `api/mock.ts` | "Reject the assertion" decision |
| `tests/backend/test_harness.py` | **New.** 38 offline harness tests |
| `tests/backend/test_tools.py`, `app/frontend/src/test/app.test.tsx` | Updated for record-only scope reports; new reject-assertion UI test |
| `docs/phase-4/*.png` | Screenshots regenerated by the smoke test |

## Commands run and results

All commands were run in the cloud development container. None reached Anthropic or Databricks.

| Command | Result |
| --- | --- |
| `uv pip install --python .venv/bin/python langgraph==1.3.2 langgraph-checkpoint-sqlite==3.2.0 anthropic==2.20.0 databricks-sdk==0.175.0` | Installed (approved) |
| `.venv/bin/python -m pytest tests/backend/test_harness.py` | `38 passed` |
| `.venv/bin/python -m pytest` | `216 passed in 20.21s` (178 before Phase 6, plus 38) |
| `npx tsc -b` (app/frontend) | No errors |
| `npx vitest run` (app/frontend) | `26 passed` |
| `npx vite build` (app/frontend) | Built, about 418 KB JS |
| `node scripts/smoke.mjs ../../docs/phase-4`, with the backend and `vite preview` running locally | Exit 0, `console errors: 0` |
| `.venv/bin/python tools/kb/verify_kb.py .` | Checks 1 to 7 PASS |

### What the harness tests cover

| Requirement | Test(s) |
| --- | --- |
| Approval before any model call; no Claude node before `authorize` | `test_no_model_call_or_claude_node_before_approval` |
| Scope change returns to approval before any Databricks work | `test_scope_change_returns_to_approval_before_any_databricks_work` (no SQL, no jobs, no provisioning event; one planning call after re-approval) |
| Human-approved Development change reruns the same sealed QA | `test_human_approved_development_change_reruns_the_same_sealed_qa`, `test_request_development_change_respects_the_repair_bound` |
| Scanned bytes equal imported bytes | `test_scanned_bytes_must_equal_imported_bytes` |
| Worst-case cost limit; lowered output limit; usage accounting | `test_worst_case_check_refuses_before_sending`, `test_output_limit_is_lowered_to_fit_and_spend_stays_under_the_cap`, `test_usage_is_accounted_at_the_configured_prices` |
| 4-source flagship and 5-source alternate | `test_flagship_two_objects_end_to_end_with_mocks`, `test_alternate_fixture_and_source_counts` |
| Role-scoped tools; no submission tool for model roles; object scope | `test_role_scoped_tools_and_no_submission_tool`, `test_object_scoped_calls_cannot_touch_another_object` |
| QA manifest refuses Development contamination | `test_qa_manifest_refuses_a_request_contaminated_with_development_code`, `test_qa_envelope_holds_only_allowed_artifact_types` |
| Repair isolation, bound and immutable diffs | `test_development_code_error_is_repaired_in_isolation`, `test_qa_error_is_repaired_without_development_code`, `test_repair_bound_ends_in_terminal_dev_failed` |
| Source-grain claim-line rule requirements | `test_prompts_require_source_grain_rules_and_the_contract_has_line_level_inputs` |
| No `eval/` reads | `test_no_eval_reads` (every file opened during a full run, and every request) |
| Security scan: one fix, then terminal | `test_scan_rejection_gets_one_fix_then_is_terminal`, `test_scan_fix_then_success` |
| Three-principal isolation | `test_flagship_two_objects_end_to_end_with_mocks` (run-as checks); existing permission tests in `test_run_flow.py` |
| Job cap, cancellation, restart idempotency | `test_job_cap_stops_new_submissions`, `test_cancel_stops_jobs_and_model_calls`, `test_restart_resumes_from_checkpoints_without_duplicate_submissions`, `test_applying_a_job_result_twice_changes_nothing` |
| `qa_failed` preserved with no repair; reject the assertion | `test_real_qa_failure_is_preserved_and_never_repaired`, `test_reject_assertion_is_recorded_and_qa_is_not_edited` |
| QA error and evidence mismatch | `test_qa_error_is_repaired_without_development_code`; existing tamper and missing-file tests in `test_run_flow.py` |
| Independent object progress and roll-up | `test_repair_bound_ends_in_terminal_dev_failed`, `test_clarification_pauses_one_object_and_resumes_after_the_answer` |
| Watcher outside the graph | `test_watcher_records_observations_only` |
| SSE provenance | `test_event_provenance_is_truthful` (model calls `mock`, tools `local`, jobs `mock`, nothing `live`) |
| Truncation, refusal and an empty answer are never success | `test_model_stops_are_never_treated_as_success` |
| `BLOCKED_LIVE` without a transport | `test_blocked_live_without_a_model_transport`, `test_anthropic_transport_refuses_without_paid_calls`, `test_watcher_process_is_inert_without_live_access` |
| API drives the workflow | `test_api_drives_the_agent_workflow` |

## Costs

| Item | Actual |
| --- | --- |
| Claude API | **NONE.** Every model response came from the scripted double (provenance `mock`) |
| Databricks compute | **NONE.** Every job ran in the in-process fake workspace (provenance `mock`) |

## Permissions: granted vs assumed

| Item | Status |
| --- | --- |
| Phase 5 design, the 4 pinned installs and `claude-opus-5-5` as the default | **Granted** at the Phase 5 design review ("Approve, use Opus 5.5") |
| Paid Claude calls | **Not granted.** `DBXAUTO_PAID_CALLS` is off, and the app never edits `.env` |
| Live Databricks (workspace, OAuth M2M orchestrator, Development and QA principals, Unity Catalog privileges, compute) | **Not granted.** All UNVERIFIED; the live adapter and watcher stay inert |
| Model prices | From Anthropic's model reference (cached 2026-11-03). **UNVERIFIED** against the live pricing page; cache-write price estimated |

## MOCK vs LIVE evidence

All Phase 6 evidence is **MOCK** or **local**:

- No job ID in any test refers to a real Databricks run.
- No model call reached Anthropic.
- The run report labels Databricks evidence "MOCK (fake workspace; no real Databricks job ran)" and model evidence `mock`.

**Live pilot: NOT RUN.** It needs explicit authorization for paid Claude calls, the live Databricks identities and compute. It would use the Phase 0.2 one-object scope fixture (`_FIXTURES/scope_cases/s01_one_object`, N = 1 developer mode).

## Unresolved decisions and known limits

1. **OQ-11, timeouts.** A job timeout becomes `blocked` and is never repaired automatically, because it may be platform-caused.
2. **Per-object threads instead of `Send` fan-out.** This refines the Phase 5 design: each object has its own checkpointed thread, so one object waiting on a person never holds another.
3. **Scan rejection of a QA notebook.** The terminal check for the `scan_rejected` state counts Development rounds (an inherited state-machine rule). The scan-fix limit of one still applies.
4. **Prompt caching.** Not enabled. Cache tokens are recorded, and enabling caching waits for a Phase 7 measurement.
5. **Clarifications during QA generation.** These are refused once Development code exists, which follows the rule that clarifications come before code generation. A person can still clarify the contract from a QA finding.
6. **Live adapter.** `databricks/live.py` is still inert. The SDK calls are filled in only at the authorized live-check milestone.

## Phase 7 readiness (IDEA §15 T1–T18)

| Test | Offline status after Phase 6 | Needs for Phase 7 |
| --- | --- | --- |
| T1 One-object slice | Harness supports N = 1 with explicit dev-slice approval (tested via re-approval) | Live pilot authorization |
| T2 Flagship | Two objects, 4 notebooks, correct statuses with mocks | Real Claude and Databricks run |
| T3 Scope | Scope mismatch → `awaiting_approval` before Databricks work (tested) | Live confirmation |
| T4 Bad inputs | Intake tests from Phase 1; clarification pause and resume tested | Claude behaviour on `n05_ambiguous_rule` |
| T5 Source grain | Prompts require source-grain and line-level checks; contract carries `claim_lines` | Real notebook content checked by the offline evaluator |
| T6 Code exception | Classified, patched as a new immutable revision, rescanned and rerun (mock) | Real stack trace |
| T7 QA failure | Preserved, never repaired; human decision paths tested | Live |
| T8 Independent objects | Tested (one object fails, the other passes; partial success) | Live |
| T9 Pre-call approval | Zero calls before approval; worst-case check; caps tested | Verify prices; paid-call authorization |
| T10 Audit and restart | Ledger links revisions, jobs, cost and graph threads; restart without duplicate submissions tested | Live restart drill |
| T11 Least privilege | Run-as checks plus fake Unity Catalog permission tests | Live permission check (needs authorization) |
| T12 Failure taxonomy | Deterministic classifier tested | Live |
| T13 QA independence | Manifest and rendered request before every QA call; contamination refused (tested) | Live manifests |
| T14 Idempotency | Results applied once; jobs reused on restart | Live rerun of a Development revision |
| T15 Cancellation | Stops model calls and new submissions; cancels active jobs (mock) | Live cancel |
| T16 Evaluator isolation | No `eval/` file opened during a full run (tested) | Offline evaluator against live outputs |
| T17 Run isolation | Per-run schemas from Phase 1 | Live two-run check |
| T18 Evidence integrity | Hash-verified evidence; tamper and missing → `qa_error` | Live |

**Stop.** Phase 6 is complete offline. Phase 7 (end-to-end tests), any paid Claude call, any live Databricks check and any expansion to other fixtures need your explicit approval.
