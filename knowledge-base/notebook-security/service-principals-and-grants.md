---
id: notebook-security.service-principals-and-grants
title: The three service principals and their per-run grants
category: notebook-security
audience: [backend-orchestrator, human-reviewer, planning]
authority: spec policy
spec_sections: ["§4A", "§6", "§10B", "§12C", "§15 T11", "§17", "C2", "C3", "C4"]
tags: [service-principal, oauth-m2m, orchestrator, development-principal, qa-principal, grants, unity-catalog]
qa_retrievable: true
---

# The three service principals and their per-run grants

## Purpose and applicability

Defines who can do what in Databricks. For the backend (which applies grants and sets run-as identities), reviewers, and the platform grant design. This page describes the design; it provisions nothing.

## Definitions and authority

*Policy (Spec §4A, §12C, C2).* All three are **OAuth machine-to-machine** service principals. No personal tokens. No credentials visible to the model.

| Principal | May | Must never |
| --- | --- | --- |
| **Orchestrator** (backend only) | `USE CATALOG`, `CREATE SCHEMA` on `poc_dev`; own per-run schemas and grant per-run privileges; write staging volume and Bronze via repository-versioned ingestion; import notebooks into the allowlisted workspace root and grant read/run; create, run, monitor and cancel jobs and set their run-as identity; read evidence files | Be the run-as identity of generated code; be visible to the model; act outside `poc_dev` and the approved workspace root |
| **Development** (run-as) | `USE SCHEMA` + `SELECT` on `run_<id>_bronze`; `USE SCHEMA`, `CREATE TABLE`, `MODIFY`, `SELECT` on `run_<id>_curated`; read/run its own notebook path | Touch other runs, other catalogs, production data; write Bronze or evidence |
| **QA** (run-as) | `USE SCHEMA` + `SELECT` on run Bronze and curated; session temp views; `WRITE VOLUME` on the run's `qa_evidence` volume only | `CREATE`, `MODIFY`, `DELETE`, `DROP` or any persistent table write; run the Development notebook |

*Confirmed by the live runs:* the orchestrator launches jobs **as** another service principal with the **Service principal: User** role on it (Manager alone is refused), and **Can run** on the imported notebook is enough for that run-as on serverless. *`UNVERIFIED`:* whether schema ownership gives the orchestrator `READ VOLUME` on the evidence volume; whether volume creation needs a separate `CREATE VOLUME` privilege; whether temp views need any privilege beyond `SELECT`; how workspace-folder permissions are named. The privilege names in the table are copied from the spec and have not been checked against current Databricks documentation yet.

## Decision rules

1. Grants are created per run after approval, scoped to that run's three schemas (§10B, C3).
2. Before any job, the backend verifies grants exist as designed (mocked in offline tests; see [permission readiness](permission-readiness-and-verification-timeline.md)).
3. Missing or excess privilege is an **infrastructure/permission** failure → `blocked`, never AI code repair.
4. Changing any principal's privileges requires re-approval (§12D).

## Synthetic examples

*Example (illustrative).* Run `r7k2`: orchestrator creates `poc_dev.run_r7k2_bronze`, `_curated`, `_evidence`; grants Development `SELECT` on Bronze and write on curated; grants QA `SELECT` on both and `WRITE VOLUME` on `run_r7k2_evidence.qa_evidence`.

*Non-happy path.* The QA principal was accidentally granted `MODIFY` on curated. The readiness check must report "excess privilege" and block the run before QA executes; T11 requires QA to be unable to mutate tables.

## Edge cases, failure conditions and escalation

- A principal is disabled mid-run: jobs fail with auth errors → infrastructure class; no AI repair.
- Grants applied but not yet effective (propagation delay): bounded infrastructure retry within the job cap, if authorized.

## Provenance

Spec §4A items 1–4, §6 (per-run schema table), §10B, §12C, §15 T11, §17 (service-principal creation and run-as permission are design-review items), changes C2, C3, C4.

## Related pages

- [Containment model](containment-model.md)
- [Per-run schema layout and retention](../databricks-operations/per-run-schema-layout-and-retention.md)
- [Glossary: execution, identity and security terms](../glossary/execution-identity-and-security-terms.md)
