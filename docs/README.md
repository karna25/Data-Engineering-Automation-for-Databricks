# Documentation

## Start here

| Page | What it covers |
| --- | --- |
| [Getting started](getting-started.md) | Install, start, first offline and live run, tests |
| [Architecture](architecture.md) | Components, Databricks layout, identities, containment, QA independence, failure handling |
| [Workflow](workflow.md) | The twelve stages of a run, the repair loop, run and object states |
| [Configuration](configuration.md) | Every environment variable, per-run caps and modes |
| [POC report](report/poc-report.md) | Objectives, live results, cost, path to success, limitations and next steps |

## Design

| Page | What it covers |
| --- | --- |
| [Agent harness](design/agent-harness.md) | The LangGraph harness design and its decisions |
| [State and routing](design/state-and-routing.md) | Graph state, routing, failure classes and human decisions |
| [Tools, context and QA isolation](design/tools-context-and-qa-isolation.md) | What each role sees and how QA independence is proven |
| [Model gateway, budget and security](design/model-gateway-budget-and-security.md) | Model calls, budget holds, the data plane and threat model |
| [Run ledger and watcher](design/run-ledger-and-watcher.md) | Facts, checkpoints, job observation and recovery |
| [Knowledge-base retrieval](design/knowledge-base-retrieval.md) | Which knowledge each role may retrieve |
| [Reference patterns](design/reference-patterns.md) | Mapping-workbook and notebook patterns this project adapts |
| [Role prompts](../prompts/README.md) | The system prompts sent to Claude |
| [Tool inventory](tools/tool-inventory.md) | The typed tools, their side effects and role scopes |
| [API](api/agentic-entry-apis.md) | HTTP endpoints used by the UI |

## Databricks platform

| Page | What it covers |
| --- | --- |
| [Platform design](platform/README.md) | Overview |
| [Service principals](platform/service-principals.md) | The three identities |
| [Unity Catalog permissions](platform/unity-catalog-permissions.md) | Standing and per-run grants |
| [Per-run schemas](platform/per-run-schemas.md) | Schema and volume layout and retention |
| [Permission-readiness checklist](platform/permission-readiness-checklist.md) | What to verify before live runs |
| [DOMD format](platform/domd-format.md) | Supported workbook structure |

## Operations

| Page | What it covers |
| --- | --- |
| [Live readiness](operations/live-readiness.md) | Live-run requirements and the preflight |
| [Troubleshooting](operations/troubleshooting.md) | Known failure signatures and their fixes |

## Quality

| Page | What it covers |
| --- | --- |
| [End-to-end test matrix](quality/e2e-test-matrix.md) | The eighteen end-to-end scenarios |
| [Security and recovery probes](quality/security-and-recovery-probes.md) | Offline security, failure and recovery probes |
| [Fixture validation](quality/fixture-validation-report.md) | Checks on the synthetic datasets |
| [Knowledge-base coverage](quality/knowledge-base-coverage.md) | Requirement traceability, open questions and the decision register |
| [Knowledge-base verification](quality/kb-verification-report.md) | Automated documentation checks and results |

## Specification and history

| Page | What it covers |
| --- | --- |
| [Product specification v4.1](specification/product-specification-v4.1.md) | The source of every policy |
| [Roadmap](roadmap.md) | Milestones and status |
| [Development history](history/) | Milestone reviews and evidence: [frontend review](history/phase-3-frontend-review.md), [integration](history/phase-4-integration-report.md), [design approval](history/phase-5-approval-checklist.md), [harness implementation](history/phase-6-implementation-evidence.md), [end-to-end preparation](history/phase-7-final-review.md) and [execution evidence](history/phase-7-execution-evidence.md) |
