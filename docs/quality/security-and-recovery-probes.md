# Phase 7 security, failure and recovery probes (Stage E, offline)

All probes ran offline, on the fake workspace with scripted Claude. They used the Phase 0.2 negative and scope fixtures as inputs; the clean flagship was never edited to create failures. Live probes need separate approval and their own run isolation.

## Intake and approval gates (T3, T4)

`test_intake_and_approval_gate_per_fixture` covers each fixture below. The expected handling was written from the Phase 0.2 fixture descriptions.

| Fixture | Intake scope | Approval |
| --- | --- | --- |
| n01 missing column | in scope, error `mapped_column_missing` | **Refused** (`validation`) |
| n03 broken join key | in scope, error `condition_column_missing` | **Refused** (`validation`) |
| n07 workbook and CSV mismatch | in scope, error `declared_source_missing` | Refused (`validation`) |
| s01 one object | `dev_slice_requires_approval` | Refused without dev-slice approval; runs with it |
| s02 three objects | `outside_poc_scope` | Refused (`scope_conflict`) without expanded-scope authorization |
| s03 no object inventory | `needs_user_confirmation` | Refused until a person confirms the object IDs; then runs |
| n02, n04, n05, n06, n08 (data faults) | in scope | Approvable: these faults surface later as clarifications, QA findings or evaluator differences |

## Gaps found by the probes, and fixed

1. **n01 and n03 could be approved.** Intake flagged their contract-to-file errors, but approval blocked only a fixed list of file errors.
   - Fix: every intake error now blocks approval (`runs.py`).
   - Covered by the gate tests above.
2. **s03 could not proceed after the person confirmed the object IDs.** Contract extraction required an inventory row, and the harness stopped both objects with a harness error.
   - Fix: when no inventory row exists but other sheets carry rows for the confirmed ID, the contract says so explicitly (`contracts.py`). Nothing is invented.
   - Covered by `test_unresolved_inventory_runs_after_the_person_confirms_object_ids`.
3. **The run page could blank on one failed refresh.** A transient refresh error replaced the whole run page, and the cancel note was lost with it. This showed up as an intermittent integration-test failure under load.
   - Fix: the page now keeps the loaded run, shows an inline note, and keeps the cancel result above the header. The test now queries the note after it moves.
   - Verified with 6 loaded runs out of 6.

## Failure routing (T6, T7, T12)

| Probe | Result |
| --- | --- |
| Permission failure in a Development job | `blocked` with `infrastructure/permission`. No repair round and no repair model call. Classified `infrastructure` |
| Code exception | Classified `code_exception`. Repaired from Dev code, error and contract only. Immutable diff stored; rescanned and rerun |
| Repair bound | Ends in terminal `dev_failed` after 2 rounds. Revisions form a parent chain with 2 diffs |
| Unsafe code (secrets access) | Rejected by the scanner. One scan fix allowed; a second rejection is terminal. Rejected code never ran |
| Real QA assertion failure | `awaiting_human_decision`. No repair. Accept, reject-assertion, Development change and contract clarification paths each tested |
| Ambiguous rule (n05) | Object pauses in `awaiting_clarification` while the other object completes |

## Isolation (T11, T13, T16)

| Probe | Result |
| --- | --- |
| QA request contaminated with Development code | Manifest check refused it; nothing was sent to the model; the object is `blocked` with `qa_isolation_violation` |
| QA-repair request | Contains QA code, its error and the QA envelope; no Development source or artifact ID |
| Development-repair request | Contains Development code, its error and the contract; no QA code |
| `eval/` access | No file under `eval/` opened during a full run; no request mentions it. The export refuses runtime-readable folders |
| Run-as identities | Development jobs run as the Development principal and QA jobs as the QA principal, never as the orchestrator. Fake Unity Catalog grants block Dev writes to Bronze and QA writes to curated |

## Recovery and control (T10, T14, T15, T17, T18)

| Probe | Result |
| --- | --- |
| Restart mid-run (new manager and harness over the same files) | Resumed from checkpoints; no duplicate submissions; planning not repeated |
| Job result applied twice | Second application changes nothing |
| Rerun of the same Development revision | New idempotency key (attempt 2); no duplicate target keys |
| Cancel while Databricks has not yet confirmed | `cancellation_pending` with both jobs unconfirmed; becomes `cancelled` once the jobs report terminal |
| Two runs on one fixture | Separate schemas; first run's tables and evidence intact |
| Tampered or missing evidence | `qa_error`, never `qa_passed` (Phase 1 tests) |

## Still needs live evidence

These need live runs: least-privilege on real Unity Catalog (T11), real Delta idempotency (T14), and cancel reaching real jobs (T15). Claude's own handling of the source-grain trap and of ambiguous or violating data (T4, T5, T7) also needs live runs. Those runs are listed in the live run plan in [the final review](../history/phase-7-final-review.md).
