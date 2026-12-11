# Roadmap

Delivery is split into milestones. Each one ends with a reviewable result and an approval gate, and no milestone starts before the previous one is approved. The full gate definitions are in the [product specification, section 14](specification/product-specification-v4.1.md#14-required-milestones--gated-incremental-development).

| Milestone | Adds | Status |
| --- | --- | --- |
| 0 | Product specification and decision register | Approved |
| 0.1 | Engineering knowledge base (`_ENGINEERING_KB/`) | Complete |
| 0.2 | Synthetic two-object DOMD and CSVs (`_FIXTURES/`), independent expected outcomes (`eval/`), service-principal, Unity Catalog permission and per-run schema design, permission-readiness checklist. Offline only | Complete |
| 1 | FastAPI business services: intake, provisioning, ingestion, static scan, artifacts, jobs, QA evidence. Permission checks mocked | Complete |
| 2 | Tool prioritization and a minimal typed tool surface ([tool inventory](tools/tool-inventory.md)) | Complete |
| 3 | React + TypeScript UI with clearly labelled mock events ([review](phase-3-frontend-review.md)) | Complete |
| 4 | Frontend and backend integration, without Claude ([report](phase-4-integration-report.md), [API](api/agentic-entry-apis.md)) | Complete |
| 5 | LangGraph harness design review, including permission design review ([design](agent-harness-design-draft.md), [approval checklist](phase-5-approval-checklist.md)) | Approved |
| 6 | Harness implementation; limited live Databricks checks only after explicit authorization ([evidence](phase-6-implementation-evidence.md)) | Complete offline; live pilot not run |
| 7 | End-to-end tests, including formal security and permission tests ([matrix](phase-7-e2e-test-matrix.md), [final review](phase-7-final-review.md)) | Offline preparation complete; live runs not run |
| 8 | Improvements driven by evidence | Planned |

Standing decisions that shape this plan are recorded in the [decision register](knowledge-base-coverage.md#risk-and-decision-register).
