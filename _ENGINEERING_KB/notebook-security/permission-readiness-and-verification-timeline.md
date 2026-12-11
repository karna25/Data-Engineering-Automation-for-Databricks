---
id: notebook-security.permission-readiness-and-verification-timeline
title: Permission readiness checklist and verification timeline
category: notebook-security
audience: [backend-orchestrator, human-reviewer, planning]
authority: spec policy
spec_sections: ["§4A", "§12C", "§14", "§15 T11", "§17", "C2"]
tags: [permissions, readiness, checklist, timeline, mocked, live-checks, phase-gates]
qa_retrievable: false
---

# Permission readiness checklist and verification timeline

## Purpose and applicability

Records **when** each identity and grant claim is checked, and the readiness checklist that later phases fill in. For reviewers and the backend. This page reflects a **standing decision from the project owner** (register entries D-02 to D-04); it does not change the approved phase sequence.

## Definitions and authority

*Standing decision (project owner, recorded in the [register](../../docs/quality/knowledge-base-coverage.md#risk-and-decision-register)):*

| Phase | What happens to permissions |
| --- | --- |
| 0.1 (this phase) | Documented as policy; no cloud or Databricks operations |
| 0.2 (offline) | Documents the three service principals, Unity Catalog permissions, per-run schemas and a **permission-readiness checklist**, alongside synthetic data, the DOMD workbook, independent expected outcomes and validation |
| 1 | Permission checks are **mocked** (SDK mocks; no live calls) |
| 5 | Permission design **reviewed** with the harness design |
| 6 | **Limited live checks**, only after explicit authorization |
| 7 | **Formal security and permission tests** (T11 and related) |

*Risk accepted by that decision:* a real platform limitation (for example the run-as permission not being grantable) may surface only in Phase 6. The checklist is designed to make that discovery cheap.

## Proposed readiness checklist *(to be completed in Phase 0.2; items are claims to verify, not facts)*

1. Three OAuth M2M service principals exist and are distinct.
2. Orchestrator has `USE CATALOG` + `CREATE SCHEMA` on `poc_dev` and nothing outside `poc_dev` and the approved workspace root.
3. Orchestrator can set run-as to the Development and QA principals (permission name `UNVERIFIED`).
4. Orchestrator cannot be selected as run-as for generated notebooks (enforced by backend validation).
5. Development has exactly the per-run Bronze read and curated write privileges.
6. QA has only `SELECT` on run Bronze/curated and `WRITE VOLUME` on the run evidence volume.
7. Negative probes defined: QA write to curated denied; Development write to Bronze denied; either reading another run's schema denied.
8. Compute profile approved; egress/package restrictions documented with what is and is not enforceable.
9. Secrets stored outside the repository; none model-visible.

## Decision rules

1. No phase may claim a permission is verified live before Phase 6 authorization.
2. Phase 1 mocked results are labelled "mocked" everywhere.
3. A failed live check in Phase 6 is a blocker for Phase 7, recorded in the register.

## Synthetic examples

*Example (illustrative).* In Phase 1, a mocked SDK returns "permission denied" for QA writing to curated; the test asserts the backend classifies it as infrastructure/permission and blocks. The result is reported as a mocked test.

*Non-happy path.* In Phase 6 the run-as assignment is rejected by the workspace. The run is `blocked`; no AI repair; the register gets a new risk entry and the user decides.

## Edge cases, failure conditions and escalation

- Platform support differs by cloud: record as `UNVERIFIED` until checked; the target is platform-neutral.

## Provenance

Project owner's standing decision (this thread's brief); Spec §4A, §12C, §14 (phase gates unchanged), §15 T11, §17.

## Related pages

- [Service principals and grants](service-principals-and-grants.md)
- [Containment model](containment-model.md)
- [Coverage and register](../../docs/quality/knowledge-base-coverage.md)
