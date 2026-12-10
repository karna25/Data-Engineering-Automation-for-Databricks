# Phase 3 frontend review

The React + TypeScript + Vite UI in `app/frontend/` runs entirely on labelled mock data. Nothing in it calls the backend, Databricks or a model. Every mock run ID starts with `mock-`, every mock event carries a `mock` flag, and a banner on every page reads **MOCK / SAMPLE**.

## Where the mock data comes from

`scripts/build_ui_mock_catalog.py` runs the real backend intake and contract extraction over six fixture bundles (flagship, alternate, `s01_one_object`, `s02_three_objects`, `s03_no_object_inventory`, `n07_workbook_csv_mismatch`) and writes `app/frontend/src/mock/catalog.json`. It never reads `eval/`, and a test fails if any app source or mock file mentions `eval/` or expected outcomes. Hashes, job IDs and timings in the run simulation are synthetic and labelled as sample.

## Screens and journeys

| Screen | What it shows |
| --- | --- |
| Runs list | Mock runs with status, object roll-up and age |
| New run | Workbook and CSV selection, a sample-bundle picker, a selected-files table with sizes, and the label "Free check: no Claude or Databricks cost" |
| Intake | Detected layout (single-header or per-object grouped headers), sheets, declared sources versus uploaded files, candidate objects, and warnings. N = 2 is the normal path; N = 1 is offered as a separate development slice; unresolved N asks the user to pick objects; other counts show `outside_poc_scope` and block approval |
| Approval | Model budget ($5) shown apart from Databricks compute; proposed caps (14 notebook submissions, 2 ingestions, 20 min per job, 90 min per run) marked as proposed; service-principal allowlist; per-run schemas; target catalog. Nothing starts until the approve button is pressed |
| Scope change | Side-by-side approved versus proposed objects; no Databricks work until re-approved |
| Clarification | The question raised during planning and a free-text answer that resumes the run |
| Run monitor | Workflow steps from intake to report, object cards, event log fed by a mock event stream, cost panel (model tokens and cost separate from compute settings), artifacts, and cancel with a pending then confirmed state |
| Object detail | Tabs for contract, notebooks (revisions, hashes, line diff), QA input manifest, evidence (actual versus expected assertion fields, verdict), jobs, tool trace (decision summaries only), and signoff |
| Human decision | Shown for a genuine `qa_failed`; offers accept as-is, request a fix, or reject. No automatic regeneration |

The standard mock scenario has O01 passing and O02 going through a development failure, a repair, a `qa_error`, a QA repair, and finally a `qa_failed` that waits for a human decision before the run settles on `partial_success`. Other scenarios cover clarification, scope change and the job cap.

## Adapters needed in Phase 4

The mock API (`src/api/mock.ts`) implements the `Api` interface in `src/api/types.ts`. Phase 4 adds an HTTP implementation and needs these from the backend:

1. A model-call ledger endpoint (empty until Phase 6).
2. A human-decision endpoint for `awaiting_human_decision`.
3. Evidence detail with per-assertion actual and expected fields.
4. A `scope_change` event shape and re-approval endpoint.
5. A cap-reached event.
6. An event stream (SSE) for the run timeline.
7. A backend fix so `qa_failed` is not briefly the final run state before `awaiting_human_decision`; the mock already holds it.

## Commands and results

Run from `app/frontend/`:

```text
$ npx tsc -b
(no output, exit 0)

$ npx vite build
dist/index.html                   0.40 kB
dist/assets/index-*.css           8.33 kB
dist/assets/index-*.js          401.28 kB
built

$ npx vitest run
Test Files  1 passed (1)
     Tests  19 passed (19)
```

There is no lint script; type checking is the static check. The 19 tests cover file selection, N = 2, N = 1, unresolved and out-of-scope states, both workbook layouts, missing files, approval gating, scope-change re-approval, the clarification flow, partial success, QA failure kept apart from QA error, the mock event stream, cancellation pending, per-object signoff, source-count flexibility, the job cap, and the hidden evaluator paths. A headless browser check of the intake, run monitor and notebook diff showed no console errors.

## Dependencies

The npm dev dependencies (React 19, TypeScript 5.9, Vite 8, Vitest 5, Testing Library, jsdom, `@types/node`) were installed locally into `app/frontend/node_modules`, which is ignored by Git, under the standing instruction to proceed without asking. No `.env` changes, cloud calls or model calls were made.
