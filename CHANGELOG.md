# Changelog

All notable changes to this project are documented here. The format follows Keep a Changelog, and the project uses semantic versioning.

## [0.3.0] - 2026-12-11

First successful live end-to-end run on Databricks serverless compute: both flagship objects built, independently tested (56/56 and 63/63 assertions) and signed off. See the [POC report](docs/report/poc-report.md).

### Added
- Live execution path behind a per-run live authorization: Databricks SDK adapter (OAuth M2M), SQL-warehouse provisioning and Bronze loads, notebook import with Can run for the matching run-as principal only, one-time serverless jobs.
- Prompt caching on every model call.
- Live-readiness preflight (`START_POC.cmd --preflight`), including the run-as role check.
- Role prompts published in `prompts/`, kept in sync with the code by a test.
- Documentation: architecture, workflow, configuration, getting started, troubleshooting, POC report; contributing guide, security policy, license, issue and pull request templates.

### Changed
- Per-request output cap raised from 15,000 to 32,000 tokens; calls stream.
- Turn limit per role raised from 12 to 20.
- Documentation reorganized into `docs/design`, `docs/operations`, `docs/quality` and `docs/history`.
- Product name: Data Engineering Automation for Databricks.
- `.env.example` holds placeholders for every workspace identifier.

### Fixed
- Tool schemas sent to the model are strict-compatible (no `maxItems` or numeric bounds); input models still enforce them.
- Scanner false rejections of `MERGE ... UPDATE SET`, `dbutils.notebook.exit` and `.strip()` on widget values.
- Notebook exceptions reported by Databricks as `INTERNAL_ERROR` are classified as code errors and get a repair round.
- `.cache()`, `.persist()` and related calls, unsupported on serverless, are rejected by the scanner.

## [0.2.0] - 2026-12-10

### Added
- LangGraph harness with planning, Development, QA, repair and reporting roles, model gateway and budget holds (offline).
- Offline end-to-end test matrix, security and recovery probes, evaluator export.
- React UI connected to the FastAPI backend; local start-up script.

## [0.1.0] - 2026-12-10

### Added
- Product specification, engineering knowledge base, synthetic fixtures and offline evaluator.
- FastAPI business services against a fake Databricks workspace; typed tool surface; React UI with labelled mock data.
