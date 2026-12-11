# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub's **Report a vulnerability** button on the repository's Security tab. Do not open a public issue. Include the affected component, steps to reproduce and the impact you expect. You will receive an acknowledgement within five working days.

## Security model

The design assumes generated code is untrusted. The main controls are:

- **Run-as isolation.** Generated notebooks run only as the Development or QA service principal, each limited by Unity Catalog grants to its own run's schemas. They never run as the orchestrator, and the orchestrator is not a workspace admin.
- **Static pre-import gate.** Every notebook revision is scanned before import for unknown imports, shell and `%run` magics, network access, embedded secrets, destructive SQL and writes outside the run's locations.
- **Revision pinning.** Notebooks are stored by SHA-256 and re-verified in the workspace before each job submission.
- **No credentials in model context.** Claude acts only through typed tools that take no identity, SQL or path arguments.
- **Explicit authorization.** Live Databricks calls and paid model calls are off by default and require a per-run live authorization at approval.

Details: [architecture](docs/architecture.md#identities-and-containment), [containment model](_ENGINEERING_KB/notebook-security/containment-model.md) and [model gateway, budget and security](docs/design/model-gateway-budget-and-security.md).

## Handling secrets

- Credentials live only in the local `.env`, which `.gitignore` excludes. `.env.example` holds placeholders only.
- Workspace URLs, account and workspace IDs and service-principal IDs are kept out of the repository.
- The readiness check and preflight scrub secrets from their output.
- The documentation checks (`tools/kb/verify_kb.py`, run by `pytest`) fail on access-token shapes, private keys and workspace host names in any Markdown file.

## Data

All datasets in this repository are fictional. Never commit real or personal data.
