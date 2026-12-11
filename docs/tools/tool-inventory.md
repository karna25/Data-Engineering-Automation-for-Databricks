# Tool inventory

The model roles (Planning, Development, QA, the two repair roles and Reporting) act only through a small set of typed tools. Every tool calls the run manager, which still enforces approvals, caps, object states and identities, so a tool can never do more than the business API behind it allows. The catalog lives in [`app/backend/dbxauto/tools.py`](../../app/backend/dbxauto/tools.py) and is served at `GET /api/tools`.

This page is the prioritized inventory required by [Spec §8](../specification/product-specification-v4.1.md#8-business-apis-versus-agentic-apis--separate-action-surfaces): what became a tool, what was merged, what was deferred, and what is deliberately kept out of the model's reach.

## Design rules

- **Run and role are bound by the harness.** No tool takes a run ID, role, identity, principal or SQL text as an argument. The harness creates the registry call with the run and role of the current graph node.
- **Typed inputs, strict validation.** Each input model rejects unknown fields and bounds every string and list. Object IDs must match `^[A-Za-z0-9_-]{1,32}$` and must be in the run's approved scope.
- **Bounded, attributable results.** Error traces are cut to 4,000 characters, exit values to 4,096, knowledge pages to 12,000. Results carry artifact IDs and hashes so decisions can cite exactly what they used.
- **Structured failures.** A failed call returns `ok: false` with one of `not_allowed`, `invalid_input`, `not_found`, `refused`, `permission_denied`, `cap_reached`, `timeout` or `internal`, a short message and whether a retry could help. Failures are observations for the model, not exceptions in the graph.
- **Every call is logged.** Each call writes a `tool_call` event with the role, tool, outcome and duration.
- **Notebook kind follows the role.** Development roles can save, run and read only Development notebooks and jobs; QA roles only QA notebooks and jobs. This enforces the [QA design input boundary](../../_ENGINEERING_KB/qa-independence/qa-design-input-boundary.md) and [repair isolation](../../_ENGINEERING_KB/qa-independence/repair-isolation.md) at the tool layer as well as in the prompt.

## Side-effect labels

| Label | Meaning | Approval needed |
| --- | --- | --- |
| `read_only` | Reads the ledger, artifacts or knowledge base | Covered by the run approval |
| `local_write` | Writes an immutable artifact or ledger record. Nothing leaves the machine | Covered by the run approval |
| `workflow_state` | Changes run or object state; may pause the run for a person | Covered by the run approval; the pause itself asks the person |
| `chargeable` | Starts Databricks compute and counts against the job cap | Covered by the run approval, within its caps |

## P1: essential (implemented)

| Tool | Side effect | Roles | Timeout | Business capability (Spec §8A) |
| --- | --- | --- | --- | --- |
| `get_object_contract` | read_only | planning, development, qa, both repairs | 30 s | 2. Resolve an object-scoped contract |
| `get_bronze_schema` | read_only | planning, development, qa, both repairs | 15 s | 5. Ingestion results (schema, counts, hashes; no rows) |
| `search_knowledge` | read_only | all | 10 s | Knowledge retrieval (Spec §5) |
| `get_knowledge_page` | read_only | all | 10 s | Knowledge retrieval (Spec §5) |
| `report_scope` | workflow_state | planning | 10 s | Scope reconciliation (Spec §10A.6) |
| `request_clarification` | workflow_state | planning, development, qa, both repairs | 10 s | Ambiguity escalation (Spec §10A.5) |
| `save_notebook` | local_write | development, qa, both repairs | 30 s | 6 and 7. Version artifacts and run the static scan |
| `run_notebook` | chargeable | development, qa, both repairs | 60 s | 7 and 8. Import the approved revision and submit the job |
| `get_job_result` | read_only | development, qa, both repairs, reporting | 30 s | 9. Run state, error trace, outputs |
| `get_notebook` | read_only | development, qa, both repairs (own kind only) | 10 s | 6. Retrieve an artifact for repair |
| `get_qa_evidence` | read_only | qa, qa_repair, reporting | 15 s | 10. QA evidence |
| `get_run_summary` | read_only | planning, reporting | 10 s | Run summary for planning and the final report |

### Consolidations

- **Save + scan → `save_notebook`.** A revision is useless until scanned, and the scan result must be attached to that exact revision, so they are one call. The scan cannot be skipped.
- **Import + submit → `run_notebook`.** Import is only valid for a scanned revision with a matching hash, immediately before submission. Exposing import separately would add a step the model could get wrong without adding any choice.
- **Poll + apply result → `get_job_result`.** Reading a finished job applies its result to the object state (including QA evidence verification) once. The model never reports success itself.
- **Inventory + profile → `get_bronze_schema`.** Column names, original headers, row counts and file hashes in one bounded answer.

## P2: useful (deferred until a need is shown)

| Candidate | Why deferred |
| --- | --- |
| `get_intake_report` | Planning gets what it needs from `get_object_contract` and `get_run_summary` |
| `list_artifacts` | Roles receive artifact IDs from the tools that create them |
| `get_source_profile` (null counts, distinct counts, sample values per Bronze column) | Useful for QA design; needs a privacy and size review of what values may enter a prompt. Revisit in harness design (milestone 5) |
| `inspect_catalog` (allowed catalogs, schemas, compute) | The approved run fixes these; the permission-readiness checklist covers verification |
| `get_ingestion_log` | `get_bronze_schema` carries the facts a model needs |

## P3: not offered to models

| Operation | Where it lives instead |
| --- | --- |
| Approve a run, budget, scope or privilege | Person, through the approval screen |
| Confirm object IDs when intake cannot resolve them | Person |
| Answer a clarification | Person |
| Provision the sandbox, ingest Bronze | Run manager, deterministically, after approval |
| Cancel a run | Person; cancellation must not depend on model judgment |
| Record signoff | Person only ([human signoff](../../_ENGINEERING_KB/agent-policies/human-signoff.md)) |
| Open a repair round | Harness, from the classified failure ([repair policy](../../_ENGINEERING_KB/agent-policies/repair-policy.md)) |
| Arbitrary SQL, shell, file system or network access | Never offered |

## Role matrix

| Tool | planning | development | qa | development_repair | qa_repair | reporting |
| --- | --- | --- | --- | --- | --- | --- |
| get_object_contract | ✓ | ✓ | ✓ | ✓ | ✓ | |
| get_bronze_schema | ✓ | ✓ | ✓ | ✓ | ✓ | |
| search_knowledge, get_knowledge_page | ✓ all pages | ✓ Development scope | ✓ `qa_retrievable` only | ✓ Development scope + repair pages | ✓ `qa_retrievable` only | ✓ all pages |
| report_scope | ✓ | | | | | |
| request_clarification | ✓ | ✓ | ✓ | ✓ | ✓ | |
| save_notebook, run_notebook, get_notebook | | Development | QA | Development | QA | |
| get_job_result | | Development jobs | QA jobs | Development jobs | QA jobs | all |
| get_qa_evidence | | | ✓ | | ✓ | ✓ |
| get_run_summary | ✓ | | | | | ✓ |

The knowledge scopes follow the [retrieval procedure](../design/knowledge-base-retrieval.md). The index is built from the `_ENGINEERING_KB/` folder only, so `eval/` is never reachable.

## Agentic API (frontend to backend)

The UI talks to these endpoints; none of them is a model tool. Business-sensitive actions such as approval, answers and signoff are recorded with the person who made them.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/runs` | Upload the instruction, DOMD and CSVs; run intake |
| `POST /api/runs/{id}/confirm-objects` | Confirm object IDs when intake reports `N` unresolved |
| `POST /api/runs/{id}/approve` | The single run approval |
| `GET /api/runs/{id}/objects/{oid}/contract` | Show the object contract |
| `GET /api/runs/{id}/objects/{oid}/clarifications`, `POST …/clarifications/{cid}/answer` | Review and answer clarifications |
| `POST /api/runs/{id}/cancel` | Cancel active jobs and the run |
| `POST /api/runs/{id}/objects/{oid}/signoff` | Record per-object signoff |
| `GET /api/runs/{id}/stream` | Object-level events, including tool calls |
| `GET /api/tools` | This catalog, with JSON schemas |

## Open items for design review

- Whether `get_source_profile` should exist, and which value samples may enter a QA prompt (P2).
- Whether timeouts should differ between the fake and live workspaces.
- How the harness turns a `cap_reached` or `permission_denied` result into a stop (milestone 5).
