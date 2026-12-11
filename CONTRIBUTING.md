# Contributing

Thank you for helping improve Data Engineering Automation for Databricks.

## Development setup

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
python -m pip install -e ".[dev,live]" -c constraints.txt
cd app/frontend && npm ci
```

The backend runs offline against a built-in fake workspace by default, so most changes need no Databricks or Anthropic account. See [getting started](docs/getting-started.md).

## Before you open a pull request

```bash
python -m pytest                              # must pass
cd app/frontend && npm test && npm run build  # must pass for UI changes
```

- **Prompts.** Prompts live in `app/backend/dbxauto/prompts.py`. After a change, bump `PROMPT_VERSION` and run `python tools/prompts/export_prompts.py`.
- **Knowledge base.** Topic pages in `_ENGINEERING_KB/` need front matter and the required sections. Rebuild the manifest with `python tools/kb/build_manifest.py .`.
- **Documentation.** Relative links and anchors must resolve; `pytest` checks them. Docs inside `_ENGINEERING_KB/` and `docs/` contain no external links, vendor names or identifiers.
- **Scanner and containment.** Changes that widen what generated notebooks may do need a test that shows the new behaviour and a short rationale in the pull request.

## Rules that are never relaxed

- No real or personal data. Fixtures are fictional.
- No secrets or workspace identifiers in code, docs, tests or commit messages. Use placeholders.
- The QA roles never receive Development code, prompts or reasoning.
- Repairs never weaken, remove or re-baseline a QA assertion.
- Files under `eval/` are never readable by runtime code or retrieval.

## Commits and pull requests

- Keep each pull request to one change, with a clear title and a description of what changed and how it was tested.
- Add an entry under an `Unreleased` heading in [CHANGELOG.md](CHANGELOG.md) for user-visible changes.
- Use the pull request template's checklist.
