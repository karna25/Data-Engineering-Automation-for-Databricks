# Permission-readiness checklist

Every item must be verified before the first live run. Until then each item is a design claim, not a fact.

| # | Item | How it is verified | When | Status |
| --- | --- | --- | --- | --- |
| 1 | Three distinct OAuth M2M service principals exist | Workspace admin console / account API listing | Live check (authorized) | Not verified |
| 2 | Orchestrator has `USE CATALOG` + `CREATE SCHEMA` on `poc_dev` and nothing outside `poc_dev` and the approved root | `SHOW GRANTS` as admin | Live check (authorized) | Not verified |
| 3 | Orchestrator can set Development and QA as job run-as | Submit a no-op job as each | Live check (authorized) | Not verified |
| 4 | Backend refuses run-as = orchestrator | Unit test of the job service | Backend tests (mocked) | Covered by tests from the backend milestone |
| 5 | Per-run grants match [the grant matrix](unity-catalog-permissions.md) | `SHOW GRANTS` on each run schema after provisioning | Live check (authorized) | Not verified |
| 6 | QA cannot write curated or Bronze tables | Negative probe job as QA | Formal security tests | Not verified |
| 7 | Development cannot write Bronze or evidence | Negative probe job as Development | Formal security tests | Not verified |
| 8 | Neither can read another run's schemas | Negative probe across two runs | Formal security tests | Not verified |
| 9 | Compute profile approved (serverless or small fixed cluster); egress and package limits documented | Workspace configuration review | Design review | Not verified |
| 10 | Secrets stored only in local untracked configuration; none model-visible | Repository scan + prompt redaction tests | Backend tests | Covered by tests from the backend milestone |

Order of verification: mocked checks in backend tests, design review of this checklist, limited live checks only after explicit authorization, then formal security and permission tests.
