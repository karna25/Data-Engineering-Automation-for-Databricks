# Roadmap

## Delivered

| Capability | Where |
| --- | --- |
| Product specification and decision register | [Decision register](quality/knowledge-base-coverage.md#risk-and-decision-register) |
| Engineering knowledge base | [`knowledge-base/`](../knowledge-base/README.md) |
| Synthetic datasets and an independent offline evaluator | [`sample-data/`](../sample-data/README.md), [`eval/`](../eval/README.md) |
| Databricks platform design: service principals, Unity Catalog permissions, per-run schemas | [Platform design](platform/README.md) |
| Backend services: intake, provisioning, ingestion, static scan, artifacts, jobs, QA evidence | [`app/backend/`](../app/backend/README.md) |
| Typed tool surface for the model roles | [Tool inventory](tools/tool-inventory.md) |
| React UI connected to the backend | [`app/frontend/`](../app/frontend/) |
| LangGraph harness with planning, Development, QA, repair and reporting roles | [Agent harness](design/agent-harness.md), [prompts](../prompts/README.md) |
| Live execution on Databricks serverless with per-run authorization | [Live readiness](operations/live-readiness.md) |
| Offline end-to-end test matrix and security probes | [Test matrix](quality/e2e-test-matrix.md), [probes](quality/security-and-recovery-probes.md) |
| First live end-to-end run: two objects built, tested and signed off | [POC report](report/poc-report.md) |

## Next

| Item | Purpose |
| --- | --- |
| Live runs of the alternate dataset and the negative and scope cases | Show behaviour beyond the flagship, against the offline evaluator |
| Repeated flagship runs | Measure pass-rate stability, elapsed time and cost variance |
| Remaining live checks (T1, T3–T7, T10, T11, T14–T17) | Complete the [test matrix](quality/e2e-test-matrix.md) with live evidence |
| Smaller model for planning and reporting | Lower cost per run |
| Multi-user deployment with workspace sign-in | Move beyond a local single-user tool |
| Scheduling and incremental loads | Production-style operation |
