# Phase 7 execution evidence

**Live runs made: none.** No paid Claude call was made and no Databricks workspace was contacted. Stages B, C and D are `NOT_RUN` because no live run envelope has been approved. Everything below is offline.

## Stage A: full offline regression

One script runs the whole regression from the repository root: `./tools/e2e/stage_a.sh`. It was run in the cloud development container on 2026-12-11 and exited with 0.

| Step | Command | Result |
| --- | --- | --- |
| Backend, harness, KB and fixture tests | `.venv/bin/python -m pytest -p no:cacheprovider` | `238 passed in 24.36s` |
| Knowledge-base checks | `.venv/bin/python tools/kb/verify_kb.py .` | Checks 1 to 7 PASS |
| Fixture validation | `.venv/bin/python -m pytest tests/fixtures` | `30 passed in 1.61s` |
| Frontend type check, unit and integration tests, build | `npx tsc -b && npx vitest run && npx vite build` (in `app/frontend`) | 3 files, `26 passed`; build OK |
| Live entry points stay inert | `python -m dbxauto.watcher`; `python tools/e2e/export_candidates.py ...` | Both print `BLOCKED_LIVE` and exit 2 |

The backend total includes:

- the 38 Phase 6 harness tests (`tests/backend/test_harness.py`);
- 22 Phase 7 offline probes (`tests/backend/test_phase7_offline.py`);
- the earlier service, tool, budget, API and Phase 4 tests.

In all of them, model responses come from a scripted double (provenance `mock`) and jobs run in the in-process fake workspace (provenance `mock`).

## Stage B, C and D: live runs

| Stage | Fixture | Status | Why |
| --- | --- | --- | --- |
| B: one-object slice (T1) | `_FIXTURES/scope_cases/s01_one_object` | NOT_RUN | No approval yet for paid Claude calls, live Databricks identities or compute |
| C: flagship (T2) | `_FIXTURES/flagship` | NOT_RUN | Same, and Stage B comes first |
| D: alternate (T3) | `_FIXTURES/alternate` | NOT_RUN | Same, and Stage C comes first |

**Live prerequisites still missing:**

- a Claude credential provided outside the app: a sign-in profile or `ANTHROPIC_API_KEY` in the process environment, never `.env` edits by the app;
- `DBXAUTO_PAID_CALLS=true` and `DBX_LIVE_ENABLED=true` set by you;
- a Databricks workspace host;
- three OAuth M2M service principals (orchestrator, Development, QA) with the Unity Catalog grants from the Phase 0.2 permission design, verified by the authorized live permission check;
- approved compute;
- the live adapter calls in `databricks/live.py`, which are filled in only at that authorized milestone.

## Independent evaluation path (ready, used offline only)

The export step is `tools/e2e/export_candidates.py`. It is deterministic, is not an agent tool and makes no model call.

- **What it writes.** It reads each approved object's curated table as the orchestrator and writes `<object_id>.csv` plus `candidate.json`. The descriptor records the run ID, run status, row counts, column lists, file SHA-256 and a `MOCK` or `LIVE` label.
- **Where it may write.** It refuses any folder inside the data directory, `app/`, `_ENGINEERING_KB/`, `_FIXTURES/`, `eval/` or `docs/`.
- **How evaluation runs.** The evaluator `eval/run_evaluation.py` runs as a separate process. Its output goes into these documents only.

Offline proof that the path works (`test_export_then_independent_evaluation`):

1. A full mocked flagship run finished.
2. The trusted test process placed the independent expected rows into the run's curated tables, simulating a correct Development result.
3. The export wrote `O01.csv`, `O02.csv` and `candidate.json` (labelled `MOCK (fake workspace)`).
4. The evaluator printed `PASS` for O01 and O02 and exited with 0.
5. After one decimal value in `O02.csv` drifted by 0.01, the evaluator printed `DIFFERENT` and exited with 1.

`test_evaluator_detects_every_mutation` runs every mutation from `eval/mutations/mutate.py` on both flagship objects: dropped row, duplicated row, changed value, decimal drift and missing column. The evaluator exits with 1 for each of them.

**This proves the export-and-evaluate wiring, not generated-code correctness.** Real candidate rows come only from live Stage C and D runs.

## Resource and model usage

| Item | Per run | Total |
| --- | --- | --- |
| Claude | None (scripted double) | None |
| Databricks compute | None (fake workspace) | None |

## Per-run schemas created

None in any real workspace. The fake workspace's schemas exist only inside test processes and vanish when they end.

## Business signoff

None recorded. Signoff is per object and only meaningful on live evidence.
