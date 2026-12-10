# Platform design

How Databricks Automation uses a Databricks workspace. These documents are the design that the backend implements; nothing here has been provisioned or tested against a live workspace yet.

| Document | Contents |
| --- | --- |
| [Service principals](service-principals.md) | The three machine identities, what each is for, and how credentials are handled |
| [Unity Catalog permissions](unity-catalog-permissions.md) | Grant matrix per identity and per run, with the statements the backend issues |
| [Per-run schemas](per-run-schemas.md) | Run ID format, schema and volume naming, lifecycle and retention |
| [Permission-readiness checklist](permission-readiness-checklist.md) | What must be verified, how, and when, before any live run |
| [DOMD format](domd-format.md) | Supported workbook sheets, column aliases and discovery rules |

Statements marked `UNVERIFIED` depend on current Databricks behavior and must be confirmed against the workspace before the first live run.
