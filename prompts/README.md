# Role prompts

These are the system prompts the backend sends to Claude, one per role. They are exported verbatim from [`app/backend/dbxauto/prompts.py`](../app/backend/dbxauto/prompts.py), which is the source of truth, by [`tools/prompts/export_prompts.py`](../tools/prompts/export_prompts.py). A test fails if an exported file drifts from the code, so the files here always match what runs.

Current prompt version: `2026-12-11.3`. Every model call records the prompt version in the run ledger.

| Role | Prompt | Produces | Tools offered |
| --- | --- | --- | --- |
| Planning | [planning.md](planning.md) | The exact object set the DOMD describes (`report_scope`) | `get_run_summary`, `get_object_contract`, `search_knowledge`, `get_knowledge_page`, `report_scope`, `request_clarification` |
| Development | [development.md](development.md) | A PySpark notebook that builds the curated target with an idempotent write | `get_object_contract`, `get_bronze_schema`, `search_knowledge`, `get_knowledge_page`, `save_notebook`, `request_clarification` |
| QA | [qa.md](qa.md) | An independent, read-only PySpark notebook that tests the target and writes JSON evidence | As Development, with QA-only knowledge pages |
| Development repair | [development-repair.md](development-repair.md) | The smallest fix to a Development notebook after a scan rejection or code error | `get_notebook` (Development only), `get_job_result`, contract, schema and knowledge tools, `save_notebook` |
| QA repair | [qa-repair.md](qa-repair.md) | A fix to a crashed QA notebook that never weakens an assertion | `get_notebook` (QA only), `get_job_result`, `get_qa_evidence`, contract, schema and knowledge tools, `save_notebook` |
| Reporting | [reporting.md](reporting.md) | A factual run summary of at most 200 words | `get_run_summary`, `get_job_result`, `get_qa_evidence` |

## How the prompts are built

Each prompt has the same structure:

1. **`ROLE:` line**, so the ledger and tests can attribute every call.
2. **Goal**, one sentence.
3. **What you may use**: the tools for that role. The harness offers only these; the [tool inventory](../docs/tools/tool-inventory.md) enforces the same scope at the tool layer.
4. **Required output**, always a single tool call (`report_scope` or `save_notebook`), so success is a recorded fact and not model text.
5. **Role rules**: data rules for Development, independence and evidence rules for QA, minimal-change rules for repair.
6. **Notebook format** (generation and repair roles): the constraints the static scanner checks, stated up front so notebooks pass on the first try: widget-driven locations, the import allow-list, no caching on serverless, and how SQL text may be built.
7. **Common rules** that are never relaxed: tools only, no invented columns or rules (ask instead), synthetic data only, and a short decision summary instead of reasoning.

## Context the prompts do not carry

Prompts hold rules, never another role's work. The task message for each call adds only the approved inputs for that role: the object contract and Bronze schema for generation, plus the failing revision and its error for repair. The QA roles never receive Development code, prompts or reasoning; a manifest of every QA context is recorded and checked before each call. See [tools, context and QA isolation](../docs/design/tools-context-and-qa-isolation.md).

## Changing a prompt

1. Edit `app/backend/dbxauto/prompts.py` and bump `PROMPT_VERSION`.
2. Run `python tools/prompts/export_prompts.py`.
3. Run `python -m pytest`.
