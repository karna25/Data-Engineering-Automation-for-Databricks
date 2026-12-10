# Databricks Automation (POC)

A local, single-user proof of concept for a **Claude-centered, LangGraph-orchestrated, tool-driven** assistant that turns a synthetic Data Object Mapping Document (DOMD) workbook plus synthetic CSV source files into curated Delta objects in a Databricks sandbox, with independently designed QA notebooks, bounded repairs and truthful evidence.

The authoritative product specification is `Databricks_Automation_IDEA_v4.1.md` (7 December 2026). It is not stored in this repository; it was supplied with the Phase 0.1 prompt.

## Current phase

**Phase 0.1 — Engineering knowledge base (documentation only).** No application code, fixtures, notebooks, cloud resources, credentials or model integrations exist in this repository. Work stops at the Phase 0.1 review gate; Phase 0.2 needs explicit approval.

| Path | What it is |
| --- | --- |
| [`_ENGINEERING_KB/`](_ENGINEERING_KB/README.md) | The runtime engineering knowledge base (nine categories) |
| [`_ENGINEERING_KB/manifest.md`](_ENGINEERING_KB/manifest.md) | Inventory of every KB file with audience, authority class and source sections |
| [`docs/knowledge-base-coverage.md`](docs/knowledge-base-coverage.md) | Requirement crosswalk, contradictions, open questions, risk and decision register |
| [`docs/knowledge-base-retrieval.md`](docs/knowledge-base-retrieval.md) | Proposed retrieval procedure and per-role retrieval scope |
| [`docs/kb-verification-report.md`](docs/kb-verification-report.md) | Documentation-only verification: script, commands and output |

## Folders that later phases will add (not created yet)

`_FIXTURES/` (Phase 0.2, uploadable synthetic inputs), `eval/` (Phase 0.2, offline answer keys, never retrievable at runtime), `app/` (Phase 1 onward).
