---
id: glossary.execution-identity-and-security-terms
title: "Glossary: execution, identity and security terms"
category: glossary
audience: [all-roles]
authority: IDEA v4.1 policy
idea_sections: ["§4A", "§6", "§9", "§10C", "§12C", "C2", "C3", "C4", "C9"]
tags: [glossary, run-schema, evidence-volume, notebook, qa-input-manifest, static-scan, sandbox, service-principal, job-run, revision, hash]
qa_retrievable: true
---

# Glossary: execution, identity and security terms

## Purpose and applicability

Definitions for notebooks, execution and identity. For every role.

## Definitions and authority

| Term | Definition | Full rule |
| --- | --- | --- |
| **Sandbox** | The authorized Databricks area for this POC: catalog `poc_dev`, approved workspace root and compute; nothing outside it | [Platform target](../databricks-operations/platform-target-and-fact-classes.md) |
| **Run schema** | One of a run's three schemas: `poc_dev.run_<run_id>_bronze`, `_curated`, `_evidence` | [Per-run layout](../databricks-operations/per-run-schema-layout-and-retention.md) |
| **Evidence volume** | The `qa_evidence` volume in the run's evidence schema; QA's only write location | [Per-run layout](../databricks-operations/per-run-schema-layout-and-retention.md) |
| **Development notebook** | AI-generated PySpark notebook that builds one curated object idempotently in the run's curated schema | [Idempotent writes](../transformation-rules/idempotent-curated-writes.md) |
| **Independently designed QA notebook** | AI-generated PySpark notebook, designed only from the QA input envelope, that checks one object read-only and writes evidence | [QA flow](../quality-and-testing/qa-flow-and-strategy.md) |
| **QA input manifest** | Immutable record of every item (ID + hash) given to a QA generation call, plus the check that no Development artifact is included | [QA input manifest](../qa-independence/qa-input-manifest.md) |
| **Static scan** | Deterministic pre-import check for forbidden patterns and destination allowlists; defense-in-depth only | [Static gate](../notebook-security/static-pre-import-gate.md) |
| **Scan rejection** | The static scan refused a revision; one targeted repair allowed, second rejection terminal | [Scan rejection](../notebook-security/scan-rejection-handling.md) |
| **Orchestrator service principal** | Backend-only OAuth M2M identity: provisioning, grants, ingestion, import, jobs, evidence reading. Never run-as for generated code | [Principals](../notebook-security/service-principals-and-grants.md) |
| **Development service principal** | Run-as identity for Development notebooks: read run Bronze, write run curated | [Principals](../notebook-security/service-principals-and-grants.md) |
| **QA service principal** | Run-as identity for QA notebooks: read-only on run Bronze/curated; write only the evidence volume | [Principals](../notebook-security/service-principals-and-grants.md) |
| **Run-as identity** | The principal a Databricks job executes as; the primary containment control | [Containment](../notebook-security/containment-model.md) |
| **Import** | Placing an approved, hash-matched notebook revision in the allowlisted workspace folder | [Job lifecycle](../databricks-operations/notebook-import-and-job-lifecycle.md) |
| **Job run / execution** | One Databricks job submission with a real run ID and observed states | [Job lifecycle](../databricks-operations/notebook-import-and-job-lifecycle.md) |
| **Tool observation** | The structured, bounded, attributable result a typed tool returns to the agent | [Platform target](../databricks-operations/platform-target-and-fact-classes.md) |
| **Immutable revision** | A sealed artifact version that is never edited; changes create a new revision with a diff | [Secrets and integrity](../notebook-security/secrets-and-artifact-integrity.md) |
| **Artifact hash** | SHA-256 of an artifact's exact bytes, recorded at seal time and checked at import and evidence verification | [Secrets and integrity](../notebook-security/secrets-and-artifact-integrity.md) |
| **Repair** | A targeted, bounded patch to an eligible failing notebook, producing a new revision | [Repair policy](../agent-policies/repair-policy.md) |

## Decision rules

1. "Run-as" and "orchestrator" are never the same identity for generated code.
2. "Sealed", "approved" and "immutable" revisions all carry a hash; without a hash, it is a draft.

## Synthetic examples

*Example (illustrative).* "QA r1 (sha256 3f1c…) ran as the QA principal, job run 9002." *Non-happy path:* "QA ran as the backend" is a policy violation, not a wording issue.

## Edge cases, failure conditions and escalation

- Exact Databricks permission names behind these identities are `UNVERIFIED` until design review.

## Provenance

IDEA v4.1 §4A, §6, §9, §10C, §12C, changes C2, C3, C4, C9.

## Related pages

- [Data and DOMD terms](data-and-domd-terms.md)
- [Governance and status terms](governance-and-status-terms.md)
