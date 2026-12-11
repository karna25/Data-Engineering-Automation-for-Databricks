# Phase 7 final review (offline preparation)

## Verdict

**The POC is not complete, and no acceptance is claimed.** Phase 7 offline preparation is done:

- the full offline regression passes;
- the export-and-evaluate path is ready;
- the T4 to T18 offline probes pass, after three gaps they found were fixed.

Every live stage is `NOT_RUN`, because no live run envelope is approved yet. See [the test matrix](../quality/e2e-test-matrix.md), [the execution evidence](phase-7-execution-evidence.md) and [the security and recovery probes](../quality/security-and-recovery-probes.md).

## Proposed live run plan (for your approval)

Each run needs its own per-run approval in the app. The model budget for each run is the configured per-run value, so the plan's model ceiling is the number of runs times that value. Databricks compute is separate. Every run uses the configured caps:

- 14 notebook jobs;
- 2 ingestion attempts;
- 20 minutes per job;
- 90 minutes per run.

| # | Stage | Fixture | Purpose | Notebook jobs (cap) |
| --- | --- | --- | --- | --- |
| 0 | Live permission check | none | Verify the three principals and their grants before any generated code runs (needs its own authorization) | 0 |
| 1 | B | `scope_cases/s01_one_object` | T1 slice: real Bronze, one Dev and one QA job, evidence | 14 |
| 2 | C | `flagship` | T2, T5, T8, T9, T10 (restart drill), T13, T14, T18; export and evaluator | 14 |
| 3 | D | `alternate` | T3 with 5 sources; T17 isolation from run 2; export and evaluator | 14 |
| 4 | E (optional) | `negative/n06_line_rule_violation` | T7: a correct QA assertion fails on real data and is preserved | 14 |
| 5 | E (optional) | `flagship` | T15: cancel while a job is running | 14 |

**Plan totals:**

- runs 1 to 3: 3 × the configured per-run model budget, at most 42 notebook jobs and 270 minutes of elapsed run time;
- runs 1 to 5: 5 × the configured per-run model budget, at most 70 notebook jobs and 450 minutes.

A run beyond the plan needs a new approval.

**Schema accumulation.** Each live run creates `run_<id>_bronze`, `run_<id>_curated` and `run_<id>_evidence` in `poc_dev`. None are deleted automatically. The final report will list them so you can decide on cleanup.

## What is needed before run 0

The current status of each item is tracked in [live readiness](../operations/live-readiness.md).

1. Approval of this plan (all five runs, or runs 1 to 3).
2. A Claude credential available to the backend process, set by you outside the app: a sign-in profile or an API key in the environment. Also `DBXAUTO_PAID_CALLS=true` and `DBXAUTO_AGENT_PHASE=true`.
3. The Databricks workspace host and three OAuth M2M service principals (orchestrator, Development, QA), set up as in the Phase 0.2 permission design. Also `DBX_LIVE_ENABLED=true`.
4. Authorization for the live permission check (run 0), and the approved compute profile.
5. Model prices re-checked against Anthropic's pricing page; they are currently UNVERIFIED.

## Gaps and proposed fixes

| Gap | Proposed fix | When |
| --- | --- | --- |
| Live Databricks adapter is inert | Implement `databricks/live.py` with the pinned SDK at the authorized live-check milestone, then run the permission check | Before run 0 |
| A QA notebook's scan rejection is counted against Development repair rounds when deciding it is terminal | Count against the QA rounds; the one scan fix still applies | Small fix, Phase 8 candidate |
| Job timeout is never auto-repaired (OQ-11) | Keep it so until live runs show whether timeouts are code-caused | Review after Stage C |
| Prompt caching is off | Measure cost per completed object on Stage C, then decide | After Stage C |

**Stop.** Nothing live runs until you approve the plan above and provide the prerequisites. Phase 8 also needs separate approval.
