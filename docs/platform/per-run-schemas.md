# Per-run schemas

Every approved run gets its own three schemas in catalog `poc_dev`, so reruns never mix data and earlier runs' evidence survives.

## Run ID

Format: `r` + `YYYYMMDD` (UTC creation date) + 4 random characters from `[a-z0-9]`, for example `r20261210k7q2`. It matches `^r[0-9]{8}[a-z0-9]{4}$`, is safe in unquoted Unity Catalog identifiers, and is unique per local ledger (the backend retries on collision).

## Layout

| Object | Name | Contents | Writer | Readers |
| --- | --- | --- | --- | --- |
| Schema | `poc_dev.run_<id>_bronze` | One raw-string Delta table per source file | Orchestrator | Development, QA |
| Volume | `poc_dev.run_<id>_bronze.staging` | Uploaded CSVs as staged | Orchestrator | Orchestrator |
| Schema | `poc_dev.run_<id>_curated` | One Delta table per curated object | Development | QA |
| Schema | `poc_dev.run_<id>_evidence` | Holds the evidence volume | Orchestrator (owner) | Orchestrator |
| Volume | `poc_dev.run_<id>_evidence.qa_evidence` | `<object_id>/<qa_revision_sha>.json` evidence files | QA | Orchestrator |

Notebooks are imported to `/Workspace/<approved_root>/runs/<id>/<object_id>/{development,qa}_<revision_sha12>`.

Bronze tables carry the audit columns `_ingest_run_id`, `_ingested_at`, `_source_file`, `_file_sha256`, `_source_row_number`. Curated tables carry `_pk`, `_run_id`, `_created_at`, `_updated_at`, `_dev_revision_sha`.

## Lifecycle

1. Created idempotently after run approval, before ingestion. Existing objects of the same run are reused after checking owner and grants.
2. Re-ingesting a file within a run replaces its Bronze table; the run's curated objects and QA results that depend on it are marked stale and must be rebuilt before the run can succeed.
3. Kept after the run ends, whatever its status.
4. Deleted only by an explicit user action outside the agent's tools. The cleanup command lists exactly which schemas it will drop and requires confirmation.
