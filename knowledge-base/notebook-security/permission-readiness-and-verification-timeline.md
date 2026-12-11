---
id: notebook-security.permission-readiness-and-verification-timeline
title: Permission readiness checklist and verification timeline
category: notebook-security
audience: [backend-orchestrator, human-reviewer, planning]
authority: spec policy
spec_sections: ["§4A", "§12C", "§14", "§15 T11", "§17", "C2"]
tags: [permissions, readiness, checklist, timeline, mocked, live-checks]
qa_retrievable: false
---

# Permission readiness checklist and verification timeline

## Purpose and applicability

Records **when** each identity and grant claim is checked, and the readiness checklist used before live runs. For reviewers and the backend. This page reflects a standing project decision (register entries D-02 to D-04).

## Definitions and authority

*Standing decision (recorded in the [register](../../docs/quality/knowledge-base-coverage.md#risk-and-decision-register)):*

| Stage | What happens to permissions |
| --- | --- |
| Design | Documented as policy: the three service principals, Unity Catalog permissions, per-run schemas and a **permission-readiness checklist** |
| Offline development | Permission checks are **mocked** (SDK mocks; no live calls) and labelled as mocked |
| Design review | Permission design **reviewed** with the harness design |
| Live preflight and first runs | **Live checks**, only after explicit authorization |
| End-to-end testing | **Formal security and permission tests** (T11 and related) |

*Risk accepted by that decision:* a real platform limitation (for example the run-as permission not being grantable) may surface only in the first live checks. The checklist is designed to make that discovery cheap. In practice the live runs showed that the orchestrator needs **Service principal: User** on each run-as principal; the preflight now checks it.

## Readiness checklist *(items are claims to verify, not facts)*

1. Three OAuth M2M service principals exist and are distinct.
2. Orchestrator has `USE CATALOG` + `CREATE SCHEMA` on `poc_dev` and nothing outside `poc_dev` and the approved workspace root.
3. Orchestrator can set run-as to the Development and QA principals (**Service principal: User** on each).
4. Orchestrator cannot be selected as run-as for generated notebooks (enforced by backend validation).
5. Development has exactly the per-run Bronze read and curated write privileges.
6. QA has only `SELECT` on run Bronze/curated and `WRITE VOLUME` on the run evidence volume.
7. Negative probes defined: QA write to curated denied; Development write to Bronze denied; either reading another run's schema denied.
8. Compute profile approved; egress/package restrictions documented with what is and is not enforceable.
9. Secrets stored outside the repository; none model-visible.

## Decision rules

1. No permission is reported as verified live before a live check has been authorized and run.
2. Mocked results are labelled "mocked" everywhere.
3. A failed live check blocks live runs until it is resolved, and is recorded in the register.

## Synthetic examples

*Example (illustrative).* In an offline test, a mocked SDK returns "permission denied" for QA writing to curated; the test asserts the backend classifies it as infrastructure/permission and blocks. The result is reported as a mocked test.

*Non-happy path.* In a live check the run-as assignment is rejected by the workspace. The run is `blocked`; no AI repair; the register gets a new risk entry and the user decides.

## Edge cases, failure conditions and escalation

- Platform support differs by cloud: record as `UNVERIFIED` until checked; the target is platform-neutral.

## Provenance

Standing project decision; Spec §4A, §12C, §14, §15 T11, §17.

## Related pages

- [Service principals and grants](service-principals-and-grants.md)
- [Containment model](containment-model.md)
- [Coverage and register](../../docs/quality/knowledge-base-coverage.md)
