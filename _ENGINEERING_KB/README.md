# Engineering knowledge base (Phase 0.1)

Runtime engineering knowledge for **Databricks Automation**, written against `Databricks_Automation_IDEA_v4.1.md` (7 December 2026). It guides future Planning, Development, independent QA, Repair and Reporting roles, the deterministic backend services, and human reviewers. It does **not** contain application code, notebooks, fixtures, mappings for the flagship objects, or evaluation answers.

## Authority hierarchy

When sources disagree, the higher one wins. The KB **never overrides actual approved mapping facts**.

1. **Uploaded DOMD + relevant source files + explicit authorized clarifications** (user input for this run)
2. **Approved per-object contract** (Planning's structured interpretation, approved in scope)
3. **This engineering KB** (policy from IDEA v4.1, then engineering guidance)
4. **Illustrative examples** (in this KB; never rules)

Within the KB, each page labels content as *Policy (IDEA v4.1 §…)*, *Guidance* or *Example*. Where IDEA v4.1 and the Phase 0.1 prompt conflict, IDEA v4.1 wins and the conflict is listed in [coverage](../docs/knowledge-base-coverage.md#contradictions-and-resolutions). Proposed values (caps, technical column names, evidence schema) are labelled as proposals; they are not approved facts.

## Navigation

| Category | Start with | What it covers |
| --- | --- | --- |
| [`domd/`](domd/) | [Minimum supported structure](domd/minimum-supported-structure.md) | DOMD terms, minimum structure and `N = unresolved`, layout variants and aliases, field semantics, lineage and lookups, intake versus interpretation, scope reconciliation, ambiguity escalation |
| [`data-contracts/`](data-contracts/) | [Keys, grain and cardinality](data-contracts/keys-grain-and-cardinality.md) | Raw CSV values, null/blank, types and decimals, keys and grain, integrity and join explosion, soft delete/freshness/dedup, source versus target grain |
| [`transformation-rules/`](transformation-rules/) | [Anti-patterns and clarification triggers](transformation-rules/anti-patterns-and-clarification-triggers.md) | Joins, filters, lookups, derivations, aggregation/window, financial arithmetic, idempotent curated writes |
| [`quality-and-testing/`](quality-and-testing/) | [QA flow and strategy](quality-and-testing/qa-flow-and-strategy.md) | QA flow, structural and value assertions, reconciliation, evidence format, `qa_error` versus `qa_failed`, where injected-input testing lives |
| [`qa-independence/`](qa-independence/) | [QA design input boundary](qa-independence/qa-design-input-boundary.md) | Allowed/forbidden QA inputs, QA input manifest, repair isolation, sealed assertions, known independence limits |
| [`notebook-security/`](notebook-security/) | [Containment model](notebook-security/containment-model.md) | Run-as containment, three principals and grants, static gate, scan rejection, secrets and hashes, permission readiness timeline |
| [`databricks-operations/`](databricks-operations/) | [Per-run schema layout](databricks-operations/per-run-schema-layout-and-retention.md) | Platform target and fact classes, per-run schemas and retention, Bronze ingestion, import and jobs, cancellation, compute and job accounting |
| [`agent-policies/`](agent-policies/) | [Failure classes](agent-policies/failure-classes.md) | Approval envelope, model budget and pre-call check, compute caps, failure classes, repair, object and run states, signoff, state ownership, independent progress |
| [`glossary/`](glossary/) | [Data and DOMD terms](glossary/data-and-domd-terms.md) | Defined vocabulary with links to full rules |

The full inventory, with audience, authority class, IDEA sections and QA retrievability for each file, is in [manifest.md](manifest.md).

## Search tags

Every topic file has YAML front matter with `id`, `category`, `audience`, `authority`, `idea_sections`, `tags` and `qa_retrievable`. Search by tag (for example `tags: [source-grain]`) or by IDEA section (`§10E`, `C9`). Common tags: `domd`, `grain`, `business-key`, `source-grain`, `join-explosion`, `decimal`, `merge`, `qa`, `evidence`, `qa-independence`, `repair`, `service-principal`, `static-scan`, `per-run-schema`, `job-cap`, `budget`, `object-state`, `roll-up`, `signoff`.

## Retrieval scope

Summary (full procedure in [docs/knowledge-base-retrieval.md](../docs/knowledge-base-retrieval.md)):

1. Structured DOMD object contract first (key-based).
2. Topic-filtered Markdown KB second (by category, tag and role).
3. RAG/vector search is **optional** and only if a later phase shows a need.
4. **Always exclude `eval/`** (and, for QA, all Development artifacts). QA may only retrieve pages marked `qa_retrievable: true`.

## Template every topic follows

Purpose and applicability → Definitions and authority → Decision rules → Synthetic examples (including a non-happy path) → Edge cases, failure conditions and escalation → Provenance → Related pages.

All examples are fully fictional and use neutral domains (deliveries, parcels, depots) or object IDs such as `O99` so that no example can be mistaken for the Phase 0.2 flagship contract.
