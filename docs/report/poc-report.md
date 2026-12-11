# Proof-of-concept report

**Data Engineering Automation for Databricks**
Report date: 11 December 2026 · Status: live proof of concept complete

## 1. Summary

Data Engineering Automation for Databricks takes a Data Object Mapping Document (DOMD) and its raw CSV source files and produces curated Delta tables in Unity Catalog, each built by a generated PySpark Development notebook and tested by an independently generated QA notebook, with hash-verified evidence and a human signoff per object.

The proof of concept set out to show that this can be done **safely, verifiably and cheaply** on a real Databricks workspace with serverless compute. It did. On 11 December 2026, run `r202612115npd` completed end to end without human intervention between approval and signoff:

| Result | Value |
| --- | --- |
| Run outcome | `success`: both objects `qa_passed` |
| O01 Curated Encounter | 56 of 56 QA assertions passed |
| O02 Curated Claim Reconciliation | 63 of 63 QA assertions passed |
| Repairs needed | None (0 scan, 0 Development, 0 QA) |
| Elapsed time, approval to roll-up | 10 minutes 2 seconds |
| Model calls | 25 |
| Estimated model spend | $1.59 |
| Databricks jobs | 4 one-time serverless jobs, all `SUCCESS` |
| Human signoff | Both objects accepted |

Getting there took four earlier live attempts on the same day. Each one stopped safely at a specific, classified cause, and each cause was fixed in code before the next attempt (section 6). No attempt wrote outside its own per-run schemas, and none ran generated code as the orchestrator.

## 2. Objectives and success criteria

| # | Objective | Criterion | Outcome |
| --- | --- | --- | --- |
| 1 | Correct curated output | Every in-scope object passes an independently designed QA notebook | Met: 119 of 119 assertions |
| 2 | Independent QA | QA context never contains Development material; proven by a recorded manifest | Met: manifest and absence check on every QA call |
| 3 | Evidence over claims | Status comes from observed job states and hash-verified evidence, never from model text | Met: both evidence hashes verified |
| 4 | Least privilege | Generated code runs only as the Development or QA principal | Met: four jobs, two run-as identities, none as orchestrator |
| 5 | Bounded cost | Spend stays within the approved per-run budget; nothing billed before approval | Met: $1.59, all calls after approval |
| 6 | Safe failure | Every failure is classified and stops or repairs within limits | Met across all five live attempts |
| 7 | Human control | Scope, live execution and business acceptance are human decisions | Met: approval with live authorization; signoff per object |

## 3. Scope

**In scope.** A local single-user application; one Databricks workspace with Unity Catalog, serverless jobs and a serverless SQL warehouse; the fictional flagship dataset in [`_FIXTURES/flagship/`](../../_FIXTURES/README.md): a DOMD workbook describing two curated objects over four CSV sources (patients, encounters, claims and claim lines; 70 rows in total).

**Out of scope.** Multi-user operation, scheduling, production deployment, real or personal data, Silver-layer modelling, and streaming sources.

## 4. Solution overview

The full design is in [architecture](../architecture.md) and [workflow](../workflow.md). In brief:

- **FastAPI backend** owns every real action. **LangGraph** runs **Claude** in six roles (planning, Development, QA, Development repair, QA repair, reporting) as bounded tool loops. Claude acts only through typed tools and never sees credentials. The role prompts are published in [`prompts/`](../../prompts/README.md).
- **SQLite ledger** records every fact; the **React** UI shows progress live.
- Each run gets its own `bronze`, `curated` and `evidence` schemas. CSVs land in Bronze as strings with audit columns.
- **Three service principals**: an orchestrator for the backend, a Development identity that can write only the run's curated schema, and a read-only QA identity that can write only the run's evidence volume.
- A **static scanner** rejects unsafe or unsupported notebook code before import. Failures are **classified by code** and each class has one response; genuine QA failures always go to a person.

## 5. Results of the successful run

### 5.1 Timeline

| Time (UTC) | Step |
| --- | --- |
| 15:56:33 | Deterministic intake; approval v1 with live authorization; run started |
| 15:56:37 | Planning resolved both object contracts |
| 15:57:09 | Provisioning done; Bronze loaded (claim_lines 23, claims 15, encounters 20, patients 12 rows) |
| 15:58:15 | O01 Development notebook generated; scan approved |
| 16:00:36 | O01 QA notebook generated; scan approved |
| 16:00:38 → 16:01:14 | O01 Development job (36 s) |
| 16:02:00 | O02 Development notebook generated; scan approved |
| 16:04:16 | O02 QA notebook generated; scan approved |
| 16:04:18 → 16:04:56 | O02 Development job (38 s) |
| 16:04:20 → 16:05:37 | O01 QA job (77 s) |
| 16:05:03 → 16:06:29 | O02 QA job (86 s) |
| 16:06:35 | Both objects `qa_passed`; run rolled up to `success` |
| 16:14 and 16:15 | O01 and O02 accepted by the reviewer |

Generation dominated elapsed time (about 7.5 of the 10 minutes); the four jobs used about 4 minutes of serverless runtime in total, partly in parallel.

### 5.2 Quality

| Object | Assertions | Pass | Fail | Error | Skipped | Evidence verified |
| --- | --- | --- | --- | --- | --- | --- |
| O01 Curated Encounter | 56 | 56 | 0 | 0 | 0 | SHA-256 match |
| O02 Curated Claim Reconciliation | 63 | 63 | 0 | 0 | 0 | SHA-256 match |

Each assertion carries a DOMD rule reference and covers one of: grain and key uniqueness, completeness against Bronze, null and type rules, and business rules including line-level checks at source grain. The generated notebooks were 9.1 KB (O01) and 11.2 KB (O02) for Development and about 23 KB each for QA.

### 5.3 Model usage and cost

Model `claude-opus-5-5`, effort `medium`, prompt caching on every call.

| Role | Calls | Output tokens | Cache-read tokens | Cache-write tokens | Est. cost |
| --- | --- | --- | --- | --- | --- |
| Planning | 3 | 691 | 16,460 | 14,566 | $0.09 |
| Development O01 | 9 | 7,342 | 114,920 | 22,966 | $0.29 |
| Development O02 | 6 | 9,405 | 64,594 | 20,905 | $0.31 |
| QA O01 | 3 | 17,466 | 26,075 | 18,030 | $0.45 |
| QA O02 | 3 | 16,998 | 26,179 | 18,099 | $0.44 |
| Reporting | 1 | 539 | 0 | 4,058 | $0.03 |
| **Total** | **25** | **52,441** | **248,228** | **98,624** | **$1.59** |

Costs are estimates from the application's price table; the provider's bill is authoritative. Uncached input was 62 tokens in total: almost all context was either written to or read from the cache.

**Effect of prompt caching.** The two earlier attempts that ran without caching cost $2.34 and $2.44 for similar work, with about 400,000 uncached input tokens each. With caching, the same context was billed at the cache-read rate. Measured against an uncached counterfactual of the same run, caching cut the input-side cost by about 61%, about 35% of total run cost; cache writes (billed above the base input rate) are now the largest input-side item.

## 6. Path to the first successful run

Five live runs were made on 11 December 2026. Each stop was the system working as designed: a classified failure, no unsafe action, and a precise cause.

| Run | Outcome | Cause | Fix |
| --- | --- | --- | --- |
| 1 | `blocked` at planning | The API rejected tool schemas containing `maxItems` under strict tool use | Send strict-compatible schemas; keep bounds in the input models |
| 2 | `failed`, both objects `scan_rejected` | Scanner false positives on `MERGE ... UPDATE SET`, `dbutils.notebook.exit` and `.strip()` on widget values | Scanner fixed; prompts state the allowed imports and SQL construction rules |
| 3 | Object blocked, run cancelled | QA reply hit the 15,000-token output cap | Cap raised to 32,000; streaming; budget gate lowers it when needed |
| 4 | `partial_success`: O02 passed, O01 blocked | Development notebook called `.cache()`, unsupported on serverless; the exception was misclassified as infrastructure | Scanner rejects caching calls; notebook exceptions are classified as code errors and get a repair round |
| 5 | **`success`** | | |

Two platform findings were confirmed along the way: the orchestrator needs **Service principal: User** (not only Manager) on each run-as principal, and **Can run** on the imported notebook is enough for a service-principal run-as on serverless. Prompt caching and a higher per-role turn limit (12 to 20) were added between runs 3 and 4. Estimated model spend across all billed live attempts was $7.90.

## 7. Security and governance

| Control | Evidence from the live runs |
| --- | --- |
| No generated code as orchestrator | All jobs ran as the Development or QA principal |
| Per-run isolation | All writes went to `run_<id>_curated` and `run_<id>_evidence` only |
| Static gate | Every revision scanned before import; unsafe and unsupported patterns rejected before reaching the workspace |
| Revision pinning | Imported notebooks re-exported and compared, and re-checked before each submission |
| QA independence | A manifest recorded for every QA model call; no Development artifact in any QA context |
| Evidence integrity | Evidence file SHA-256 verified against the notebook's own report |
| Secrets | Credentials only in the local untracked `.env`; never in prompts, logs, notebooks or the repository |
| Human control | Live execution authorized per run; business acceptance recorded per object |

## 8. Limitations

- **One dataset, two objects.** The successful run used the flagship fixtures. The alternate dataset, the eight negative cases and the three scope cases are verified offline but have not yet been run live.
- **Single run.** Reliability across repeated runs has not been measured; the model's output varies between runs.
- **Estimated costs.** Spend figures come from the application's price table.
- **QA designed by the same model family.** QA is isolated from Development code and reasoning, but shares the model; correlated misunderstanding of an ambiguous rule is possible. Human signoff remains the acceptance gate.
- **Local single-user deployment.** No multi-user access control, scheduling or high availability.

## 9. Recommendations and next steps

1. Run the alternate dataset and the negative and scope cases live, and report per-case outcomes against the offline evaluator in [`eval/`](../../eval/README.md).
2. Repeat the flagship run several times to measure pass-rate stability, elapsed time and cost variance.
3. Compare a smaller model for the planning and reporting roles to lower cost further.
4. Package the backend as a Databricks App or containerized service with workspace sign-in for multi-user use.
5. Add scheduling and incremental loads once the batch path is proven at larger volumes.

## 10. References

- [Architecture](../architecture.md) · [Workflow](../workflow.md) · [Configuration](../configuration.md)
- [Product specification v4.1](../specification/product-specification-v4.1.md)
- [Engineering knowledge base](../../_ENGINEERING_KB/README.md)
- [Live readiness](../operations/live-readiness.md) · [Troubleshooting](../operations/troubleshooting.md)
- [End-to-end test matrix](../quality/e2e-test-matrix.md) · [Security and recovery probes](../quality/security-and-recovery-probes.md)
- [Role prompts](../../prompts/README.md)
