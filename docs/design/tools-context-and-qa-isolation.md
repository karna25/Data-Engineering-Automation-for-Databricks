# Tools, context and QA isolation

The tools each model role may call, the controlled tool loop, how context is built, and how QA and repair stay isolated. The tools are the essential set in `app/backend/dbxauto/tools.py`; see the [tool inventory](../tools/tool-inventory.md).

## Tool inventory for the harness

Common to every tool:

- **Owner:** the run manager.
- **Inputs:** Pydantic models with `extra="forbid"`.
- **Bound by the harness, never by the model:** run ID, role and identity.
- **Results:** bounded, as listed below.
- **Errors:** `not_allowed`, `invalid_input`, `not_found`, `refused`, `permission_denied`, `cap_reached`, `timeout`, `internal`, each with a `retryable` flag.

| Tool | Signature (model-visible fields) | Side effect | Identity behind it | Response bound | Timeout | Typical errors |
| --- | --- | --- | --- | --- | --- | --- |
| `get_object_contract` | `object_id` | read only | local | contract JSON, artifact ID, hash | 30 s | `not_allowed` (not in scope) |
| `get_bronze_schema` | `tables?: list[str] ≤ 20` | read only | local ledger | columns, headers, row counts, file hashes; no row values | 15 s | `not_found` before ingestion |
| `search_knowledge` | `query`, `category?`, `tags?`, `limit ≤ 10` | read only | local | titles, IDs, snippets | 10 s | `invalid_input` |
| `get_knowledge_page` | `page_id` | read only | local | ≤ 12,000 characters | 10 s | `not_allowed` (QA scope) |
| `report_scope` | `object_ids ≤ 20`, `dependencies_changed`, `notes ≤ 1,000` | workflow state | local | recorded; whether reconciliation will interrupt | 10 s | `not_allowed` (non-planning role) |
| `request_clarification` | `object_id`, `question ≤ 2,000`, `rule_refs ≤ 20` | workflow state | local | clarification ID; the node interrupts | 10 s | `refused` (after generation) |
| `save_notebook` | `object_id`, `source ≤ 200,000`, `parent_artifact_id?`, `change_summary ≤ 2,000` | local write | local | artifact ID, hash, scan verdict, findings ≤ 20 | 30 s | `refused` (wrong kind for role) |
| `run_notebook` | `object_id`, `artifact_id` | chargeable | orchestrator submits; run-as Development or QA | submission ID, state | 60 s | `cap_reached`, `refused` (unscanned), `permission_denied` |
| `get_job_result` | `submission_id` | read only (applies a recorded result once) | local ledger | state, failure class, error ≤ 4,000, exit ≤ 4,096 | 30 s | `not_found` |
| `get_notebook` | `artifact_id` | read only | local | source of the role's own kind only | 10 s | `not_allowed` (other kind) |
| `get_qa_evidence` | `object_id` | read only | local ledger | verdict, hash status, assertions (bounded) | 15 s | `not_allowed` (Development roles) |
| `get_run_summary` | none | read only | local | statuses, counts, costs | 10 s | none |

**No submission from the model.** `run_notebook` stays in the catalog, but the graph does not offer it to generation and repair roles. Submission is the deterministic `submit_*` node after both revisions are scanned. The tool remains for a possible later role that drives its own test runs, behind the same checks. Offering fewer chargeable choices to the model is the safer default.

### Controlled tool loop

```text
Illustrative pseudocode, not harness code.

run_role(node, role, context, tools, max_turns = 12):
  messages ← context.initial_messages()
  repeat up to max_turns:
    stop if the run's cancel flag is set
    reservation ← budget.reserve_worst_case(node, messages, tools)   -- refused if not affordable
    response ← gateway.call(role, messages, tools, reservation)       -- tool_choice auto, strict schemas
    if response.stop_reason = refusal  → fail node "model_refused"
    if response was truncated          → fail node "truncated_output" (never run a cut-off tool call)
    calls ← tool_use blocks in response
    if no calls                        → node checks its own exit condition and finishes
    results ← registry.call(run, role, tool, arguments) for each call  -- run and role bound by the harness
    append the assistant turn and one user turn holding every tool result
    if node.exit_condition_met(results) → finish
  fail node "turn_limit"
```

**Guardrails in the loop:**

- **Exposed tools.** The model sees only its role's tools. An unknown tool or an extra field is an `invalid_input` observation, not an exception.
- **Strict schemas.** Tool definitions use `strict: true` with `tool_choice: auto`. Current Opus and Sonnet models reject forced tool choice, so the prompt names the expected exit tool instead.
- **No escape hatches.** There is no arbitrary Python, SQL, shell, file or network tool. Catalog, schema and identity are never arguments.
- **Exit conditions.** Each node defines its own exit condition, for example "`save_notebook` returned `approved`". The model cannot declare success.
- **Turn limit.** Hitting the turn limit fails the node with a recorded reason, and the failure taxonomy decides what happens next.

## Context building

**Priority order:**

1. **The object contract.** The resolved per-object DOMD rows, sources, keys, grain, rules and answered clarifications, from `contracts.py`. It always comes first and is never truncated. If it cannot fit, the node fails with `context_too_large` and asks for a person.
2. **The Bronze schema.** Columns and original headers, counts and hashes. There are no row values. Profiling values (the P2 `get_source_profile`) needs a privacy review first.
3. **Knowledge-base topic pages.** Chosen by the role's scope and the contract's rule types, for example financial arithmetic, decimal precision, or source grain before aggregation.
4. **Role prompt sections** (below).

**Vector search** is not part of the design. The knowledge base is about 60 short pages with categories and tags. Keyword search plus explicit page choice is enough until retrieval misses are measured or 8.

**Limits:**

- Error traces are cut to 4,000 characters. The excerpt keeps the exception type, message and the innermost frames that reference notebook cells; the rest is replaced by a marker with a character count.
- Exit values are cut to 4,096 characters.
- Knowledge pages are cut to 12,000 characters.
- `get_bronze_schema` returns at most 20 tables.

**Compaction** across turns keeps:

- every artifact ID and hash cited so far;
- the contract;
- the latest error excerpt;
- business rules and grain constraints, verbatim.

It drops earlier tool results first. It is done by the harness: old tool results are replaced with one-line summaries written by code. Nothing is rewritten by the model.

**`eval/`** is never retrievable. The knowledge base root is fixed to `knowledge-base/`, the API denies `eval/` paths, and no tool takes a path.

### Role prompts by section

Each role prompt has the same sections. Contents are reviewed against the knowledge base; the current text is in [`prompts/`](../../prompts/README.md):

1. **Role and goal.** One paragraph.
2. **What you may use.** The role's tools and when to use each.
3. **Inputs you are given.** The contract, the schema and the knowledge topics, each listed with its artifact ID.
4. **Required output.** The exit tool and the notebook format rules (see the [data plane](model-gateway-budget-and-security.md#h-data-plane-identity-and-evidence-contract)).
5. **Rules that are never relaxed.** Grain, idempotent writes, no hard-coded schema names, and the parameters taken from widgets.
6. **When to ask a person.** Ambiguity rules.
7. **Reporting.** A short decision summary for the event log. This is a summary of choices, not reasoning.

Models are not asked for their reasoning, and thinking content is never stored or shown.

## F. Independent QA

### QA input boundary

The QA generation role receives only:

- the object contract (DOMD rows, rules, keys, grain, answered clarifications);
- the Bronze schemas for the object's sources;
- the declared target table name, columns and grain from the DOMD;
- source characteristics: row counts and file hashes, with no values;
- knowledge-base pages marked `qa_retrievable`;
- the QA conventions: evidence schema, widget names and exit summary format.

**It never receives:**

- Development code, prompts, tool calls, decisions or summaries;
- Development artifact IDs;
- job results of Development notebooks other than "succeeded or not", which it does not need;
- expected outputs or anything from `eval/`.

### Sealed manifest, before every QA call

1. **Assemble.** The context builder assembles the request from the allowed artifacts only.
2. **Write the manifest.** It writes a `qa_input_manifest` artifact listing every input artifact ID and hash, the knowledge page IDs and hashes, the model, the role prompt version and the tool list.
3. **Store the request.** It writes the exact rendered request, redacted of any secret (there should be none), as a `rendered_request` artifact.
4. **Absence check.** An automated check scans the rendered request for:
   - any Development artifact ID of the run (`development_*:*:<run_id>:*`);
   - any Development notebook hash;
   - distinctive Development source lines: hashed 5-line shingles from the Development revisions, matched against the request;
   - the words of Development change summaries.

   A hit blocks the call and records `qa_isolation_violation`.
5. **Send.** Only then is the call sent. The manifest ID is stored on the model-call row.

**Sealing.** When the QA revision's scan is approved, its artifact ID and hash are written to the object branch as sealed. From then on:

- `submit_qa` runs only that revision.
- Changing it needs a `qa_error` repair round or a person's "clarify the contract" decision, which starts a new manifest.
- The sealed QA notebook compares *observed* curated rows with its own assertions at run time. It never receives Development's expectations.

### Repair isolation

| Repair | Sees | Never sees |
| --- | --- | --- |
| Development repair | Development code (the role's own kind via `get_notebook`), its bounded error, the contract, the Bronze schema, and the person's decision and the failing assertion's description and rule reference when the repair was human-authorized | QA code, QA manifest, expected or observed values from QA evidence |
| QA repair | QA code, QA error or evidence problem, the QA manifest's inputs | Development code, prompts, summaries or artifact IDs |

**Enforcement** happens in three layers:

- **Tools:** `get_notebook` refuses the other kind, and `get_qa_evidence` is refused to Development roles.
- **Context builder:** the same absence check runs before QA repairs.
- **Prompts.**

**A genuine `qa_failed` is never repaired automatically.** No edge from `observe_qa` on `qa_failed` leads to a repair node. Assertions and expected values are never changed to reach a pass.

## Known limits

- **Shared knowledge.** Isolation is of inputs, not of knowledge. Both roles read the same DOMD, so a DOMD error can make both notebooks wrong in the same way. That is why QA failures go to a person and why the offline evaluator exists. See [known independence limits](../../knowledge-base/qa-independence/known-independence-limits.md).
- **Paraphrase.** The absence check catches identifiers and copied code, not paraphrase. Paraphrase is prevented by never giving QA the Development material in the first place.
