# Engineering knowledge base

The rules Databricks Automation follows when it reads a mapping workbook, builds and tests curated objects, runs code in Databricks and reports results. The AI roles (Planning, Development, QA, Repair and Reporting) retrieve these pages while they work, the backend services implement them, and reviewers use them to check that a run behaved correctly.

Each page covers one topic and is short enough to read in a few minutes. Pages state the rule, show how to apply it, give a fictional example (including one that goes wrong) and say when to stop and ask a person.

## Which source wins

When sources disagree, the higher one wins. The knowledge base never overrides approved mapping facts.

1. **The uploaded DOMD and source files, plus clarifications the user has authorized** for this run
2. **The approved contract for each object**: the structured reading of the DOMD that the user approved
3. **This knowledge base**: policy from the [product specification](../docs/specification/product-specification-v4.1.md) first, then engineering guidance
4. **Examples in this knowledge base**, which illustrate and never set rules

On each page, content is labelled *Policy* (required by the specification), *Guidance* (recommended practice) or *Example*. Values marked *proposal* are recommended defaults still awaiting design review, and anything marked `UNVERIFIED` is a platform detail to confirm against current Databricks documentation.

## Areas

| Area | Start here | Covers |
| --- | --- | --- |
| [Mapping documents](domd/) | [Minimum supported structure](domd/minimum-supported-structure.md) | What a DOMD must contain, layouts and header aliases, field semantics, lineage and lookups, intake versus interpretation, scope changes, when to ask |
| [Data contracts](data-contracts/) | [Keys, grain and cardinality](data-contracts/keys-grain-and-cardinality.md) | Raw CSV values, null and blank, types and decimals, keys and grain, join explosion, soft deletes and duplicates, source- versus target-grain rules |
| [Transformation rules](transformation-rules/) | [Anti-patterns and clarification triggers](transformation-rules/anti-patterns-and-clarification-triggers.md) | Joins and filters, derivations and defaults, aggregation and windows, financial arithmetic, idempotent curated writes |
| [Quality and testing](quality-and-testing/) | [QA flow and strategy](quality-and-testing/qa-flow-and-strategy.md) | How QA runs, structural and value checks, reconciliation, the evidence format, `qa_error` versus `qa_failed`, where injected-input tests live |
| [QA independence](qa-independence/) | [QA design input boundary](qa-independence/qa-design-input-boundary.md) | What QA may and may not see, the QA input manifest, repair isolation, sealed assertions, known limits |
| [Notebook security](notebook-security/) | [Containment model](notebook-security/containment-model.md) | Run-as identities, the three service principals and their grants, the static scan, scan rejections, secrets and hashes, permission readiness |
| [Databricks operations](databricks-operations/) | [Per-run schema layout](databricks-operations/per-run-schema-layout-and-retention.md) | Platform target, per-run schemas and retention, Bronze ingestion, notebook import and jobs, cancellation, compute and job limits |
| [Agent policies](agent-policies/) | [Failure classes](agent-policies/failure-classes.md) | Approval, model budget, compute limits, failure handling, repair, object and run states, human signoff, state ownership |
| [Glossary](glossary/) | [Data and DOMD terms](glossary/data-and-domd-terms.md) | Every term used above, each linked to its full rule |

The [manifest](manifest.md) lists every page with its audience, authority, specification sections, tags and whether the QA role may read it.

## Reading paths

- **New to the project:** glossary → [minimum supported structure](domd/minimum-supported-structure.md) → [QA flow](quality-and-testing/qa-flow-and-strategy.md) → [failure classes](agent-policies/failure-classes.md) → [run states](agent-policies/run-states-and-roll-up.md).
- **Building the backend:** [per-run schemas](databricks-operations/per-run-schema-layout-and-retention.md), [Bronze ingestion](databricks-operations/bronze-ingestion-contract.md), [static scan](notebook-security/static-pre-import-gate.md), [job lifecycle](databricks-operations/notebook-import-and-job-lifecycle.md), [state ownership](agent-policies/state-ownership-and-reconciliation.md).
- **Reviewing a run:** [QA outcome classification](quality-and-testing/qa-outcome-classification.md), [known independence limits](qa-independence/known-independence-limits.md), [human signoff](agent-policies/human-signoff.md).

## Page format

Every page has YAML front matter (`id`, `title`, `category`, `audience`, `authority`, `spec_sections`, `tags`, `qa_retrievable`) and the same sections:

Purpose and applicability · Definitions and authority · Decision rules · Synthetic examples · Edge cases, failure conditions and escalation · Provenance · Related pages

Examples use neutral fictional domains (parcels, depots, deliveries) and object IDs such as `O99`, so none can be mistaken for a real mapping or an expected result.

## Retrieval and access

1. The structured object contract is retrieved first, by key.
2. Pages are then filtered by area, tag and role, and searched as plain Markdown. Vector search is optional and added only if it proves necessary.
3. `eval/` is never readable by runtime roles or tools.
4. The QA role may read only pages marked `qa_retrievable: true`, and never any Development artifact.

Details and the per-role access table are in [knowledge-base retrieval](../docs/design/knowledge-base-retrieval.md).

## Maintaining the knowledge base

- Keep one topic per page, using the section layout above, and add new pages to the manifest.
- Cite the specification section a rule comes from under **Provenance**.
- Never add real names, credentials, workspace addresses or expected results.
- Run the documentation checks described in the [verification report](../docs/quality/kb-verification-report.md) after every change.
