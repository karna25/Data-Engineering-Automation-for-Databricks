# Knowledge-base coverage, contradictions, open questions and decision register

Crosswalks every knowledge-base requirement in the knowledge-base brief (Sections 2, 2A and 3, plus the Section 4 quality bar and Section 5 deliverables) to the file and heading that implements it. Paths are relative to the repository root. `KB/` means `knowledge-base/`.

## Understanding of the product

Data Engineering Automation for Databricks is a local, single-user POC. A user uploads one DOMD workbook, synthetic CSVs and one instruction. Free, deterministic intake counts curated objects (`N`) from a minimum DOMD structure; the user gives one bounded approval (scope, identities, Claude model budget, compute/job/time caps). Then a Claude-centered LangGraph workflow interprets per-object contracts, the backend provisions per-run schemas and ingests raw-string Bronze, and per object Claude generates one Development and one independently designed QA PySpark notebook. Notebooks are statically scanned, imported as hash-checked immutable revisions and run under least-privilege Development and read-only QA service principals (never the orchestrator). QA reads real Bronze and curated data and reports via an exit-value summary plus a hash-verified evidence file. Failures are classified before any bounded, isolated repair; QA assertion failures are preserved for humans. SQLite holds facts, LangGraph holds position. Formal acceptance is two objects (O01 encounter grain, O02 claim grain).

No blockers were found when the knowledge base was written. The gaps below are recorded as open questions, with their resolution where one was decided.

## Requirement crosswalk

### Brief section 2 — product and scope

| ID | Requirement | Implemented in |
| --- | --- | --- |
| S2-1 | One DOMD, synthetic CSVs, one instruction; Claude + LangGraph + typed tools | [KB README](../../knowledge-base/README.md#engineering-knowledge-base); [platform target](../../knowledge-base/databricks-operations/platform-target-and-fact-classes.md#definitions-and-authority) |
| S2-2 | Dynamic discovery of `N` via minimum DOMD structure; `N = unresolved` path | [minimum structure](../../knowledge-base/domd/minimum-supported-structure.md#decision-rules) |
| S2-3 | Acceptance at two objects (O01/O02 grains); `N ≠ 2` outside scope; `N = 1` dev slice; changed list → `awaiting_approval` | [terminology](../../knowledge-base/domd/domd-terminology-and-object-model.md#definitions-and-authority); [scope reconciliation](../../knowledge-base/domd/intake-vs-interpretation-and-scope-reconciliation.md#decision-rules) |
| S2-4 | Four flagship source tables; mappings finalized in the sample datasets, not here | [terminology](../../knowledge-base/domd/domd-terminology-and-object-model.md#definitions-and-authority) |
| S2-5 | Deterministic CSV ingestion → raw Bronze → curated; per-run schemas; no Silver; idempotent MERGE/scoped overwrite | [Bronze ingestion](../../knowledge-base/databricks-operations/bronze-ingestion-contract.md#definitions-and-authority); [per-run layout](../../knowledge-base/databricks-operations/per-run-schema-layout-and-retention.md#definitions-and-authority); [idempotent writes](../../knowledge-base/transformation-rules/idempotent-curated-writes.md#definitions-and-authority) |
| S2-6 | Two Dev + two independent QA notebooks; QA reads real data via temp views; exit value + evidence file | [QA flow](../../knowledge-base/quality-and-testing/qa-flow-and-strategy.md#the-flow-as-the-spec-defines-it) |
| S2-7 | Three OAuth M2M principals | [principals and grants](../../knowledge-base/notebook-security/service-principals-and-grants.md#definitions-and-authority) |
| S2-8 | Local single-user; no login; SQLite ledger; checkpoints are position only | [state ownership](../../knowledge-base/agent-policies/state-ownership-and-reconciliation.md#definitions-and-authority) |

### Brief section 2A — abstracted reference patterns

| ID | Requirement | Implemented in |
| --- | --- | --- |
| P-1 | One mapping sheet per object, target-first, grouped two-row headers with three bands | [layout variants](../../knowledge-base/domd/layout-variants-and-alias-discovery.md#definitions-and-authority) |
| P-2 | Transformation text styles; `N/A` sources; lookup/rules tab; sample mapping tab | [mapping semantics](../../knowledge-base/domd/mapping-field-semantics.md#definitions-and-authority) |
| P-3 | Data traps: one-to-many description tables, soft-delete flags, trim before join, composite keys | [join explosion](../../knowledge-base/data-contracts/referential-integrity-and-join-explosion.md#decision-rules); [soft delete](../../knowledge-base/data-contracts/soft-delete-freshness-and-deduplication.md#decision-rules); [raw values](../../knowledge-base/data-contracts/source-csv-and-raw-values.md#decision-rules); [keys](../../knowledge-base/data-contracts/keys-grain-and-cardinality.md#decision-rules) |
| P-4 | Development notebook patterns (parameters, source read, technical columns, create-if-not-exists, MERGE, JSON exit) | [idempotent writes](../../knowledge-base/transformation-rules/idempotent-curated-writes.md#decision-rules); [joins](../../knowledge-base/transformation-rules/joins-filters-and-lookups.md#definitions-and-authority) |
| P-5 | QA notebook patterns observed, and why injection is not adopted | [injected-input testing](../../knowledge-base/quality-and-testing/injected-input-testing-and-eval-boundary.md#definitions-and-authority) |
| P-6 | Binding adaptation table (PySpark only, self-contained, parameters, proposed technical columns, dedup and null-fill anti-patterns, no QA injection, JSON evidence, MERGE on contract key) | [anti-patterns](../../knowledge-base/transformation-rules/anti-patterns-and-clarification-triggers.md#definitions-and-authority) |
| P-7 | No names imitating originals | [verification report](kb-verification-report.md#check-5--proprietary-and-reference-identifier-audit) |

### Brief section 3 — categories

| ID | Requirement | Implemented in |
| --- | --- | --- |
| A-1 | Minimum DOMD structure and `N = unresolved`; names deferred to the sample datasets | [minimum structure](../../knowledge-base/domd/minimum-supported-structure.md#decision-rules) |
| A-2 | Layout variants, grouped headers, single header, alias discovery | [layout variants](../../knowledge-base/domd/layout-variants-and-alias-discovery.md#decision-rules) |
| A-3 | Objects, source inventory vs object count, field mapping elements, transformation styles, `N/A`, cross-tab refs, lookups, filter/join, lineage, rule IDs, dependency graphs | [terminology](../../knowledge-base/domd/domd-terminology-and-object-model.md#decision-rules); [mapping semantics](../../knowledge-base/domd/mapping-field-semantics.md#decision-rules); [lineage](../../knowledge-base/domd/lineage-rule-ids-and-lookups.md#definitions-and-authority) |
| A-4 | Lookup data rule (no hidden source dependency) | [lineage and lookups](../../knowledge-base/domd/lineage-rule-ids-and-lookups.md#decision-rules) |
| A-5 | Unpaid intake vs semantic interpretation; scope reconciliation | [intake vs interpretation](../../knowledge-base/domd/intake-vs-interpretation-and-scope-reconciliation.md#definitions-and-authority) |
| A-6 | Ambiguous/missing-key escalation; illustrative mapping schema | [ambiguity and schema](../../knowledge-base/domd/ambiguity-escalation-and-illustrative-schema.md#illustrative-object-contract-schema-illustrative-example) |
| B-1 | Raw header preservation, inference caveats, leading zeros, trimming | [raw values](../../knowledge-base/data-contracts/source-csv-and-raw-values.md#definitions-and-authority) |
| B-2 | Null/blank semantics | [null and blank](../../knowledge-base/data-contracts/null-and-blank-semantics.md#decision-rules) |
| B-3 | Types and decimal precision | [types](../../knowledge-base/data-contracts/types-and-decimal-precision.md#decision-rules) |
| B-4 | Business and composite keys, cardinality, optional relationships, target grain | [keys and grain](../../knowledge-base/data-contracts/keys-grain-and-cardinality.md#definitions-and-authority) |
| B-5 | Reference integrity; join explosion; reconciliation errors without inventing requirements | [integrity and explosion](../../knowledge-base/data-contracts/referential-integrity-and-join-explosion.md#decision-rules) |
| B-6 | Soft-delete flags, freshness, deduplication | [soft delete and dedup](../../knowledge-base/data-contracts/soft-delete-freshness-and-deduplication.md#decision-rules) |
| B-7 | Target-checkable vs source-grain-before-aggregation rules | [source vs target grain](../../knowledge-base/data-contracts/source-grain-vs-target-grain-rules.md#decision-rules) |
| C-1 | Joins, filters, lookup validation | [joins, filters, lookups](../../knowledge-base/transformation-rules/joins-filters-and-lookups.md#decision-rules) |
| C-2 | Conditional derivations, string normalization, mapping defaults | [derivations](../../knowledge-base/transformation-rules/derivations-normalization-and-defaults.md#decision-rules) |
| C-3 | Nested/window patterns, grouping, line-to-header aggregation | [aggregation](../../knowledge-base/transformation-rules/aggregation-and-window-patterns.md#decision-rules) |
| C-4 | Financial arithmetic with exact decimals | [financial arithmetic](../../knowledge-base/transformation-rules/financial-arithmetic.md#decision-rules) |
| C-5 | When to require human clarification | [clarification triggers](../../knowledge-base/transformation-rules/anti-patterns-and-clarification-triggers.md#clarification-triggers-always-ask) |
| C-6 | Idempotent writes, key preservation, MERGE vs scoped overwrite, technical columns, revision lineage, rerun semantics | [idempotent writes](../../knowledge-base/transformation-rules/idempotent-curated-writes.md#decision-rules) |
| C-7 | Section 2A anti-patterns; no final O01/O02 transformations; no generator template | [anti-patterns](../../knowledge-base/transformation-rules/anti-patterns-and-clarification-triggers.md#definitions-and-authority) |
| D-1 | Per-object QA checks (grain, completeness, cardinality, values, missing/extra rows and columns, negative/boundary, null/duplicate, source-grain financial, reconciliation, audit traceability, evidence) | [grain and completeness](../../knowledge-base/quality-and-testing/grain-completeness-and-cardinality-checks.md#decision-rules); [value assertions](../../knowledge-base/quality-and-testing/value-rule-and-boundary-assertions.md#decision-rules); [reconciliation](../../knowledge-base/quality-and-testing/reconciliation-and-source-grain-financial-checks.md#decision-rules) |
| D-2 | QA flow exactly as the spec defines; no test tables, invocation or cleanup | [QA flow](../../knowledge-base/quality-and-testing/qa-flow-and-strategy.md#the-flow-as-the-spec-defines-it) |
| D-3 | QA evidence format proposal | [evidence format](../../knowledge-base/quality-and-testing/qa-evidence-format.md#proposed-shapes-proposal-finalize-at-design-review) |
| D-4 | `qa_error` vs `qa_failed`; missing/mismatched evidence is `qa_error` | [outcome classification](../../knowledge-base/quality-and-testing/qa-outcome-classification.md#decision-rules) |
| D-5 | Where injected-input testing lives | [injected-input testing](../../knowledge-base/quality-and-testing/injected-input-testing-and-eval-boundary.md#decision-rules) |
| D-6 | No answer keys or evaluator outcomes in the runtime KB | [verification report](kb-verification-report.md#check-6--hidden-expected-answers) |
| E-1 | Allowed and forbidden QA design inputs | [QA input boundary](../../knowledge-base/qa-independence/qa-design-input-boundary.md#definitions-and-authority) |
| E-2 | QA input manifest and refusal | [QA input manifest](../../knowledge-base/qa-independence/qa-input-manifest.md#decision-rules) |
| E-3 | Repair isolation | [repair isolation](../../knowledge-base/qa-independence/repair-isolation.md#definitions-and-authority) |
| E-4 | Immutable QA revisions; failures not repair candidates; human approval for Dev edits | [sealing](../../knowledge-base/qa-independence/sealing-and-assertion-immutability.md#decision-rules) |
| F-1 | Run-as identity primary; static scan defense-in-depth; scanners cannot prove safety | [containment](../../knowledge-base/notebook-security/containment-model.md#definitions-and-authority) |
| F-2 | Orchestrator, Development and QA principal rights | [principals and grants](../../knowledge-base/notebook-security/service-principals-and-grants.md#definitions-and-authority) |
| F-3 | Allowlists; forbidden patterns | [static gate](../../knowledge-base/notebook-security/static-pre-import-gate.md#definitions-and-authority) |
| F-4 | Scan rejection handling | [scan rejection](../../knowledge-base/notebook-security/scan-rejection-handling.md#definitions-and-authority) |
| F-5 | No secrets anywhere; hashes; approved immutable revisions only | [secrets and integrity](../../knowledge-base/notebook-security/secrets-and-artifact-integrity.md#decision-rules) |
| F-6 | Permission names `UNVERIFIED` | [principals and grants](../../knowledge-base/notebook-security/service-principals-and-grants.md#definitions-and-authority); [readiness timeline](../../knowledge-base/notebook-security/permission-readiness-and-verification-timeline.md#readiness-checklist-items-are-claims-to-verify-not-facts) |
| G-1 | Platform-neutral target; `poc_dev`; observed vs illustrative facts | [platform target](../../knowledge-base/databricks-operations/platform-target-and-fact-classes.md#definitions-and-authority) |
| G-2 | Per-run schema layout, writers/readers, retention | [per-run layout](../../knowledge-base/databricks-operations/per-run-schema-layout-and-retention.md#definitions-and-authority) |
| G-3 | Raw Bronze with audit columns; re-ingestion replaces | [Bronze ingestion](../../knowledge-base/databricks-operations/bronze-ingestion-contract.md#decision-rules) |
| G-4 | Notebook import; jobs submit/poll/cancel; real run IDs/states; timeout/retry evidence | [job lifecycle](../../knowledge-base/databricks-operations/notebook-import-and-job-lifecycle.md#lifecycle) |
| G-5 | Model spend vs compute spend; job-cap accounting | [compute and job accounting](../../knowledge-base/databricks-operations/compute-authorization-and-job-accounting.md#decision-rules) |
| G-6 | Cancellation propagation, `cancellation_pending` | [cancellation](../../knowledge-base/databricks-operations/cancellation-propagation.md#decision-rules) |
| H-1 | Unpaid intake → one bounded approval → re-approval triggers | [approval envelope](../../knowledge-base/agent-policies/approval-envelope.md#decision-rules) |
| H-2 | Per-run model budget, 15,000 output tokens per request, illustrative split, pre-call worst-case check | [model budget](../../knowledge-base/agent-policies/model-budget-and-pre-call-check.md#definitions-and-authority) |
| H-3 | Compute cap proposal (14 jobs, 2 ingestion, 20/90 min) | [compute cap policy](../../knowledge-base/agent-policies/compute-cap-policy.md#definitions-and-authority) |
| H-4 | Failure classes | [failure classes](../../knowledge-base/agent-policies/failure-classes.md#definitions-and-authority) |
| H-5 | Repair rules | [repair policy](../../knowledge-base/agent-policies/repair-policy.md#decision-rules) |
| H-6 | Object states, run states, ordered roll-up, per-object signoff | [object states](../../knowledge-base/agent-policies/object-states.md#definitions-and-authority); [run states and roll-up](../../knowledge-base/agent-policies/run-states-and-roll-up.md#definitions-and-authority); [human signoff](../../knowledge-base/agent-policies/human-signoff.md#definitions-and-authority) |
| H-7 | State ownership: SQLite, checkpoints, reconciliation, watcher | [state ownership](../../knowledge-base/agent-policies/state-ownership-and-reconciliation.md#decision-rules) |
| H-8 | Independent objects continue; blocked shown as blocked/skipped | [independent progress](../../knowledge-base/agent-policies/independent-object-progress.md#decision-rules) |
| I-1 | Glossary of all required terms | [data terms](../../knowledge-base/glossary/data-and-domd-terms.md#definitions-and-authority); [execution terms](../../knowledge-base/glossary/execution-identity-and-security-terms.md#definitions-and-authority); [governance terms](../../knowledge-base/glossary/governance-and-status-terms.md#definitions-and-authority) |

### Brief sections 4 and 5 — quality bar and deliverables

| ID | Requirement | Implemented in |
| --- | --- | --- |
| Q-1 | Every topic has purpose, definitions, decision rules, synthetic example with non-happy path, edge cases/escalation, provenance, related pages | Enforced by [verification check 3](kb-verification-report.md#check-3--required-sections-in-every-topic-file) |
| Q-2 | Sample-data business definitions not locked as policy | Pages say "finalized in the sample datasets"; examples use fictional `O99`-style objects |
| R-1 | KB README with navigation, search tags, retrieval scope, authority hierarchy | [KB README](../../knowledge-base/README.md#which-source-wins) |
| R-2 | Manifest of all files | [manifest](../../knowledge-base/manifest.md) |
| R-3 | This crosswalk, contradictions, open questions, register | This file |
| R-4 | Retrieval procedure and per-role scope | [retrieval](../design/knowledge-base-retrieval.md#per-role-retrieval-scope) |
| R-5 | Documentation-only verification with commands and output | [verification report](kb-verification-report.md) |

## Contradictions and resolutions

| ID | Contradiction | Resolution |
| --- | --- | --- |
| X-1 | Spec §10A: each mapping **row** carries the object ID. The brief's §2 also allows an object-inventory entry naming the sheet. | The spec wins: row-level object ID is policy. Sheet-level binding kept as a proposal (OQ-06). |
| X-2 | Spec §10A: exact sheet/column names to be finalized later. Brief: names set with the sample datasets. | Compatible: the knowledge base defines concepts and discovery rules; the sample datasets and intake fix names and aliases. |
| X-3 | Spec §10C writes the evidence location as `poc_dev.run_<run_id>_evidence/qa_evidence/...`, mixing a dotted schema name with a path. | KB treats it as a logical location; physical volume path syntax `UNVERIFIED` (OQ-08). |
| X-4 | The brief's §3A adds the lookup data rule, which the spec does not state. | Not a conflict; recorded as engineering guidance pending approval (D-09). |
| X-5 | Spec §5's glossary list includes terms the brief's list does not (import, execution, evidence, repair, partial success, mapping). | Both lists covered in the glossary. |
| X-6 | Spec §6 asks the fixture DOMD to contain "QA scenarios", while §6 (C10) says nothing in `sample-data/` may state or imply expected results. | Not resolved here (OQ-07). The sample datasets phrase scenarios as rules, not outcomes. |

The five gaps from the earlier v4.1 review are listed as open questions OQ-01 to OQ-05. They are **not** resolved as policy.

## Open questions

| ID | Question | Where it shows | Owner / when |
| --- | --- | --- | --- |
| OQ-01 | **Object-state contradictions.** `qa_failed` is called terminal yet moves to `awaiting_human_decision`; `dev_failed`, `qa_error` and `scan_rejected` are both transient and terminal under one name; next states after a human decision are not defined. | [object states](../../knowledge-base/agent-policies/object-states.md#known-contradictions-recorded-not-resolved--oq-01) | Design review |
| OQ-02 | **No timeout on `cancellation_pending`.** A run can stay non-terminal indefinitely if Databricks never confirms. | [cancellation](../../knowledge-base/databricks-operations/cancellation-propagation.md#decision-rules) | Design review |
| OQ-03 | **QA independence limited by a shared reading of the mapping.** Dev and QA share one Claude-produced contract; a shared misreading passes QA. | [known limits](../../knowledge-base/qa-independence/known-independence-limits.md#definitions-and-authority) | Design review |
| OQ-04 | **120-minute worst case against the 90-minute cap.** Sequential Dev 1+2 and QA 1+2 jobs at 20 min each = 120 min per object. | [job accounting](../../knowledge-base/databricks-operations/compute-authorization-and-job-accounting.md#synthetic-examples) | User / design review |
| OQ-05 | **Late permission testing.** | **Settled** by the project owner's standing decision (D-02 to D-04); kept here for traceability. | Closed |
| OQ-06 | Row-level versus sheet-level object-ID binding in mapping sheets. **Decided (D-11).** | [minimum structure](../../knowledge-base/domd/minimum-supported-structure.md#definitions-and-authority) | Sample datasets |
| OQ-07 | "QA scenarios" in the fixture DOMD versus no expected results in `sample-data/`. **Decided (D-12).** | [injected-input testing](../../knowledge-base/quality-and-testing/injected-input-testing-and-eval-boundary.md#edge-cases-failure-conditions-and-escalation) | Sample datasets |
| OQ-08 | Physical evidence-volume path syntax, exit-value size limit, evidence file naming on rerun. | [evidence format](../../knowledge-base/quality-and-testing/qa-evidence-format.md#definitions-and-authority) | Design review |
| OQ-09 | Exact Databricks permission names (run-as another service principal, volume privileges, workspace folder permissions). | [principals and grants](../../knowledge-base/notebook-security/service-principals-and-grants.md#definitions-and-authority) | Platform design documents; live preflight checks |
| OQ-10 | Verdict precedence when a verified evidence file has both `fail` and `error` assertions. | [evidence format](../../knowledge-base/quality-and-testing/qa-evidence-format.md#decision-rules) | Design review |
| OQ-11 | Telling a code-caused timeout from a platform-caused timeout. | [failure classes](../../knowledge-base/agent-policies/failure-classes.md#edge-cases-failure-conditions-and-escalation) | Backend services and design review |
| OQ-12 | Whether an object in `awaiting_human_decision` blocks the run roll-up. | [run states](../../knowledge-base/agent-policies/run-states-and-roll-up.md#edge-cases-failure-conditions-and-escalation) | Design review |
| OQ-13 | Re-ingestion within a run after curated output exists: rebuild curated? invalidate QA? **Decided (D-13).** | [Bronze ingestion](../../knowledge-base/databricks-operations/bronze-ingestion-contract.md#edge-cases-failure-conditions-and-escalation) | Design review |
| OQ-14 | Retention/cleanup policy and `<run_id>` format (Spec §17). **Decided (D-14).** | [per-run layout](../../knowledge-base/databricks-operations/per-run-schema-layout-and-retention.md#definitions-and-authority) | Sample datasets and design review |
| OQ-15 | Approve the lookup data rule as policy. | [lineage and lookups](../../knowledge-base/domd/lineage-rule-ids-and-lookups.md#definitions-and-authority) | User |
| OQ-16 | What counts as a "useful" output limit in the pre-call check. | [model budget](../../knowledge-base/agent-policies/model-budget-and-pre-call-check.md#edge-cases-failure-conditions-and-escalation) | Design review |
| OQ-17 | How the reserve for other objects is computed. | [model budget](../../knowledge-base/agent-policies/model-budget-and-pre-call-check.md#edge-cases-failure-conditions-and-escalation) | Design review |
| OQ-18 | Whether the 2 infrastructure retries are a separate sub-cap or only part of the 14-job arithmetic. | [compute cap policy](../../knowledge-base/agent-policies/compute-cap-policy.md#synthetic-examples) | User / design review |

## Risk and decision register

### Standing decisions (from the project owner)

| ID | Decision | Effect on the KB |
| --- | --- | --- |
| D-01 | The knowledge base is documentation only: no cloud or Databricks operations while it is written. | Nothing provisioned or called. |
| D-02 | The sample datasets are built offline. They cover synthetic data, the DOMD workbook, independent expected outcomes and validation, and also documents the three service principals, Unity Catalog permissions, per-run schemas and a permission-readiness checklist. | [readiness timeline](../../knowledge-base/notebook-security/permission-readiness-and-verification-timeline.md#definitions-and-authority) |
| D-03 | Permission checks are **mocked in offline development** and **reviewed at design review**. | Same page; mocked results must be labelled mocked. |
| D-04 | **Limited live checks** only after explicit authorization; **formal security and permission tests** in end-to-end testing. | Same page; closes OQ-05. |
| D-05 | The five v4.1 review gaps are recorded as open questions, not resolved as policy. | OQ-01 to OQ-04 (OQ-05 settled by D-02 to D-04). |

### Knowledge-base decisions (reversible at review)

| ID | Decision |
| --- | --- |
| D-06 | KB split into 57 focused topic files with YAML front matter; manifest generated from front matter. |
| D-07 | Examples use neutral fictional domains and object IDs like `O99`, so nothing reads as the flagship contract or an answer key. |
| D-08 | QA retrieval restricted to `qa_retrievable: true` pages (44 of 57). |
| D-09 | Lookup data rule recorded as engineering guidance pending approval (OQ-15). |
| D-11 | Mapping rows carry an object ID; a sheet-level binding is accepted only when the object inventory names the sheet, and the row-level ID wins ([DOMD format](../platform/domd-format.md)). Closes OQ-06. |
| D-12 | Fixture `QA_Scenarios` sheets state rules to check, never outcomes; all expected results live in `eval/`. Closes OQ-07. |
| D-13 | Re-ingesting a file within a run marks dependent curated objects and QA results stale; they must be rebuilt before the run can succeed ([per-run schemas](../platform/per-run-schemas.md)). Closes OQ-13. |
| D-14 | Run ID format `r<YYYYMMDD><4 chars>`; schemas kept until explicit user cleanup, which lists what it will drop and asks for confirmation. Closes OQ-14. |
| D-15 | Final curated technical columns: `_pk`, `_run_id`, `_created_at`, `_updated_at`, `_dev_revision_sha`. |
| D-16 | Provisional, for design review: objects in `awaiting_clarification` or `awaiting_human_decision` count as waiting, so the run reports that waiting state instead of `running`. Assertion verdict precedence is fail > error > pass, and an all-skipped result is an error (OQ-10 stays open until confirmed). |
| D-10 | Until OQ-01 is decided, the ledger proposal reports `is_terminal` and `repair_rounds_remaining` alongside state names instead of inventing new states. |

### Spec §17 design-review items (all open)

| ID | Item | KB page |
| --- | --- | --- |
| R17-1 | Live Anthropic model ID, pricing, prompt caching, per-call reserve, per-role output limits passing the worst-case check | [model budget](../../knowledge-base/agent-policies/model-budget-and-pre-call-check.md) |
| R17-2 | Workspace/account; creation of the three principals; run-as permission; UC grants; compute type; egress policy; schema/workspace paths | [principals and grants](../../knowledge-base/notebook-security/service-principals-and-grants.md) |
| R17-3 | Whether 14 jobs / 2 ingestion / 20 min / 90 min fits sandbox limits and spend | [job accounting](../../knowledge-base/databricks-operations/compute-authorization-and-job-accounting.md) |
| R17-4 | Retention/cleanup policy; `<run_id>` format | [per-run layout](../../knowledge-base/databricks-operations/per-run-schema-layout-and-retention.md) |
| R17-5 | Final DOMD sheet/column variations and supported fixture contracts | [minimum structure](../../knowledge-base/domd/minimum-supported-structure.md) |
| R17-6 | QA evidence JSON schema and size bounds | [evidence format](../../knowledge-base/quality-and-testing/qa-evidence-format.md) |
| R17-7 | Typed tool catalog (P1/P2/P3), URLs, CORS, optional RAG | [retrieval](../design/knowledge-base-retrieval.md) |
| R17-8 | LangGraph checkpointer, watcher startup/recovery, SQLite design, cancellation/reconciliation, UI approval details | [state ownership](../../knowledge-base/agent-policies/state-ownership-and-reconciliation.md) |
| R17-9 | Final per-object repair bound (proposal: two rounds) | [repair policy](../../knowledge-base/agent-policies/repair-policy.md) |

### Risks

| ID | Risk | Mitigation in KB | Status |
| --- | --- | --- | --- |
| R-01 | Static scan mistaken for a security boundary | [containment](../../knowledge-base/notebook-security/containment-model.md) states the run-as identity is primary | Open; covered by end-to-end tests |
| R-02 | Permission limits discovered late (run-as grant not possible) | Readiness checklist (D-02), mocked checks (D-03), limited live checks (D-04) | Accepted by owner |
| R-03 | Correlated Dev/QA error via shared contract (OQ-03) | Human contract review before signoff; offline evaluator | Open |
| R-04 | Heavy-repair runs end `budget_exhausted` (OQ-04) | Recorded; caps unchanged | Open |
| R-05 | Answer-key leakage into runtime context | `eval/` excluded by allowlist indexing; verification check 6 | Open; covered by end-to-end test T16 |
| R-06 | Cost estimate differs from provider billing | The spec states the guard is not a billing guarantee | Accepted per spec |
| R-07 | Storage growth from retained per-run schemas | Explicit user cleanup only (OQ-14) | Open |
| R-08 | Unverified product facts (permission names, exit-value limit, cast behavior) treated as fact | Marked `UNVERIFIED`; verification counts the markers | Open |

## Verification summary

Documentation-only checks were run with Python standard library scripts. Results, exact commands and output are in [kb-verification-report.md](kb-verification-report.md). No live Databricks, model or agent test was run, and none is claimed.
