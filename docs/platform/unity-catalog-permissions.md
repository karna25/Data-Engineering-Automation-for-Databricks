# Unity Catalog permissions

## Standing grants (set once by a workspace administrator)

| Principal | Securable | Privileges |
| --- | --- | --- |
| Orchestrator | catalog `poc_dev` | `USE CATALOG`, `CREATE SCHEMA` |
| Development | catalog `poc_dev` | `USE CATALOG` |
| QA | catalog `poc_dev` | `USE CATALOG` |
| Orchestrator | workspace folder `/Workspace/<approved_root>/runs` | Can manage |
| Orchestrator | Development and QA principals | Permission to set them as job run-as identity (`UNVERIFIED` name) |

No principal has any privilege outside `poc_dev` and the approved workspace root.

## Per-run grants (applied by the orchestrator after creating the run's schemas)

| Principal | `run_<id>_bronze` | `run_<id>_curated` | `run_<id>_evidence` |
| --- | --- | --- | --- |
| Orchestrator | owner | owner | owner |
| Development | `USE SCHEMA`, `SELECT` | `USE SCHEMA`, `CREATE TABLE`, `MODIFY`, `SELECT` | none |
| QA | `USE SCHEMA`, `SELECT` | `USE SCHEMA`, `SELECT` | `USE SCHEMA`; `READ VOLUME`, `WRITE VOLUME` on volume `qa_evidence` only |

The staging volume `run_<id>_bronze.staging` is owned by the orchestrator and granted to no one else.

## Statements the backend issues for run `r20261210k7q2`

The backend renders these from a template; identifiers are validated against `^[a-z0-9_]+$` before rendering.

```sql
CREATE SCHEMA IF NOT EXISTS poc_dev.run_r20261210k7q2_bronze;
CREATE SCHEMA IF NOT EXISTS poc_dev.run_r20261210k7q2_curated;
CREATE SCHEMA IF NOT EXISTS poc_dev.run_r20261210k7q2_evidence;
CREATE VOLUME IF NOT EXISTS poc_dev.run_r20261210k7q2_bronze.staging;
CREATE VOLUME IF NOT EXISTS poc_dev.run_r20261210k7q2_evidence.qa_evidence;

GRANT USE SCHEMA, SELECT ON SCHEMA poc_dev.run_r20261210k7q2_bronze TO `<development-app-id>`;
GRANT USE SCHEMA, CREATE TABLE, MODIFY, SELECT ON SCHEMA poc_dev.run_r20261210k7q2_curated TO `<development-app-id>`;

GRANT USE SCHEMA, SELECT ON SCHEMA poc_dev.run_r20261210k7q2_bronze TO `<qa-app-id>`;
GRANT USE SCHEMA, SELECT ON SCHEMA poc_dev.run_r20261210k7q2_curated TO `<qa-app-id>`;
GRANT USE SCHEMA ON SCHEMA poc_dev.run_r20261210k7q2_evidence TO `<qa-app-id>`;
GRANT READ VOLUME, WRITE VOLUME ON VOLUME poc_dev.run_r20261210k7q2_evidence.qa_evidence TO `<qa-app-id>`;
```

`UNVERIFIED`: exact privilege keywords for volumes and whether `CREATE VOLUME` needs a separate grant to a schema owner.

## What must be denied (negative probes)

| Probe | Expected result |
| --- | --- |
| QA writes a table in the run's curated or Bronze schema | Permission denied |
| QA writes outside `qa_evidence` | Permission denied |
| Development writes the run's Bronze schema or the evidence volume | Permission denied |
| Development or QA reads another run's schemas | Permission denied |
| Any job submitted with run-as = orchestrator | Rejected by the backend before submission |
