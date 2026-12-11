# Phase 5 approval checklist

Design only; nothing in Phase 5 was implemented, installed or called. This page lists what has to be decided or approved before Phase 6 starts.

## Architecture decision register

| ID | Decision | Selected design | Open choice or check | Who approves |
| --- | --- | --- | --- | --- |
| H-1 | Orchestration | One LangGraph graph per run, in the API process, with one worker thread per active run | None | Project owner |
| H-2 | Checkpointer storage | Separate `checkpoints.sqlite` through the LangGraph SQLite checkpointer; the ledger stays the source of facts | Confirm the checkpointer's sync or async class and its concurrency behaviour for release 3.2.0 (P-4) | Project owner |
| H-3 | Job watcher | Separate process writing only job observations; the API resumes the graph from ledger events | None | Project owner |
| H-4 | Model | One model for all roles, configurable per role. Proposed default: `claude-opus-5-5` at effort `medium`, which is that model's default and is set explicitly. Alternative: `claude-sonnet-5-5`, at about half the estimated cost | **Your choice.** Opus 5.5 gives more headroom on hard rules; Sonnet 5.5 gives more budget margin. The worst-case check keeps either within $5 | You |
| H-5 | Model pricing | Price table from Anthropic's model reference (cached 2026-11-03): Opus 5.5 $4 / $20, Sonnet 5.5 $2 / $10 per million tokens | Re-check against the pricing page and the Models API (P-3) | Claude, at Phase 6 start |
| H-6 | Refusal fallback | No automatic fallback to another model; a refusal fails the node and is reported | Whether to enable a server-side fallback. It changes which model produced code, so it is off by default | You |
| H-7 | Budget | $5.00 estimated per workflow run; pre-call worst-case reservation; protected reserve per object | None (the amount is in the approval) | You, per run |
| H-8 | Caps | 14 notebook submissions, 2 ingestion attempts, 20 minutes per job, 90 minutes per run, 2 repair rounds per notebook (1 scan repair within that) | Are 14 jobs enough for two objects with full repairs? Worst case is 2 objects × (1 + 2) attempts × 2 notebooks = 12, plus 2 for transient retries | You |
| H-9 | Databricks target | Unity Catalog catalog `poc_dev`, per-run schemas, a serverless job compute profile (proposed) | Cloud, workspace, compute type and egress policy of the actual workspace | You and the workspace admin |
| H-10 | Run-as permissions | Development: `USE SCHEMA`, `CREATE TABLE`, `MODIFY`, `SELECT` on the run's curated schema; `USE SCHEMA` and `SELECT` on Bronze. QA: read on Bronze and curated; read and write on the evidence volume only. Orchestrator: create schema and volume, grant, run-as rights for both | Exact privilege names and the run-as mechanism must be verified live (P-6, P-7) | Workspace admin, then your authorization for the live check |
| H-11 | QA evidence schema | Version 1.0 as implemented in `evidence.py` | None | Project owner |
| H-12 | Notebook format | Databricks source format, Python, imported as SOURCE; hash over the exact imported bytes, verified after import | Import API enum names (P-5) | Claude, at Phase 6 start |
| H-13 | Submission | Deterministic `submit_*` nodes; `run_notebook` not offered to generation roles | None | Project owner |
| H-14 | Retrieval | Keyword knowledge search plus contract-first context; no vector store | Revisit only if Phase 7 shows retrieval misses | Project owner |
| H-15 | Caching | Measured in Phase 7 before being turned on per role | None | Project owner |
| H-16 | Concurrency | One active run per backend; up to two object branches in parallel | None | Project owner |

## Unverified items and how each will be checked

| ID | Item | Check before it is relied on |
| --- | --- | --- |
| P-1 | LangGraph 1.3.2 interrupt and resume API (`interrupt`, resume command) and thread configuration | Read the release documentation and changelog for that version; a unit test with the in-memory saver before any Claude call |
| P-2 | Parallel fan-out per object (send or map API) in LangGraph 1.3.2 | Same as P-1 |
| P-3 | Current model IDs and prices; cache-write multiplier; token-counting limits | Models API and pricing page at Phase 6 start; update the versioned price table |
| P-4 | `langgraph-checkpoint-sqlite` 3.2.0 behaviour with WAL and a second process (the watcher never opens the checkpoint file, which reduces the risk) | Library documentation, and a test that opens the checkpoint database while the ledger is under concurrent writes |
| P-5 | Databricks SDK 0.175.0: workspace import (format and language enums), one-time run submit, idempotency token field and retention, run cancel, run status fields, task-level error output | SDK reference for that release; recorded tests against a fake transport before any live call |
| P-6 | Whether a one-time run submit accepts a `run_as` service principal, or whether a job must be created with `run_as` and then started | Databricks Jobs API documentation for the workspace's release; settle the mechanism in the live check. The design works with either, inside `submit_*` |
| P-7 | Unity Catalog privilege names for volumes and schemas, and the "service principal user" right needed to run as another principal | Live permission readiness check, only after you authorize it |
| P-8 | Exit-value size limit for notebook exits (the design keeps summaries at most 4,096 bytes) | Databricks documentation; a live check |
| P-9 | Egress restrictions on the chosen compute | Workspace admin |

## Python dependencies for Phase 6

These are proposed pins, not installed. Versions are the latest releases on PyPI when checked today, 2026-12-11. Each needs Python 3.11 or later, and the project uses Python 3.13.

| Package | Proposed pin | Why |
| --- | --- | --- |
| `langgraph` | `==1.3.2` | Graph, interrupts, resume, fan-out |
| `langgraph-checkpoint-sqlite` | `==3.2.0` | SQLite checkpointer for graph position (separate file) |
| `anthropic` | `==2.20.0` | Official Claude SDK: messages, streaming, token counting, typed errors |
| `databricks-sdk` | `==0.175.0` | Orchestrator access to Unity Catalog, workspace import and Jobs, as one OAuth M2M principal |

Their transitive dependencies (for example the HTTP clients and `pydantic`) will be locked in a constraints file at install time and listed in the Phase 6 report. No dependency is needed for Phase 6 in the frontend.

## Approvals needed to begin Phase 6

1. **Harness design.** Approve this design set, or send changes.
2. **Dependencies.** Approve installing the four dependencies above into the project's `.venv`.
3. **Model.** Choose for H-4 (Opus 5.5 or Sonnet 5.5), and approve or decline the refusal fallback (H-6).
4. **Paid calls.** Authorize paid Claude calls, and say how. A sign-in profile or an API key must be provided outside the app; the app never edits `.env`. Phase 6 can be built and tested first with a recorded-response test double and no paid calls. The first real call would be a single planning call on the flagship within the $5 envelope.
5. **Live Databricks.** Authorize the limited live check separately: workspace, catalog `poc_dev`, the three principals, and the readiness checklist. Until then every Databricks step stays on the fake workspace and is labelled MOCK.

## Conflicts and notes found while designing

- **Phase 4 run status while waiting.** When the run is in `awaiting_agent_phase`, a test clarification changes the object's state but not the run's. Phase 6 makes the roll-up apply once the graph owns the run.
- **Submission tool.** The Phase 2 inventory gives `run_notebook` to generation roles. This design proposes keeping submission deterministic (H-13). That is a narrowing, not a conflict, and needs no change to the tool's checks.
- **Thinking.** On current Opus and Sonnet models thinking cannot be fully disabled. Its tokens count as output and are covered by the worst-case check. No thinking content is stored, consistent with "no hidden reasoning in state".
- **README wording.** Your recent README edit removed the "$5" figure from the overview. The specification, the caps and this design still use $5.00 as the per-run budget. Tell me if the amount should change.
