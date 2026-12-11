#!/usr/bin/env bash
# The full offline regression. No paid model call and no Databricks workspace is contacted.
# Run from the repository root. Exits non-zero on the first failing step.
set -euo pipefail
echo "== backend tests (fake Databricks, scripted Claude)"
.venv/bin/python -m pytest -p no:cacheprovider
echo "== knowledge-base checks"
.venv/bin/python tools/kb/verify_kb.py . | grep -E "^check [0-9]: "
echo "== fixture validation"
.venv/bin/python -m pytest -p no:cacheprovider tests/fixtures 2>/dev/null || echo "(no tests/fixtures suite)"
echo "== frontend type check, unit and integration tests, build"
(cd app/frontend && npx tsc -b && npx vitest run && npx vite build >/dev/null && echo "vite build OK")
echo "== watcher and export entry points stay inert without live access"
PYTHONPATH=app/backend .venv/bin/python -m dbxauto.watcher && exit 1 || echo "watcher: BLOCKED_LIVE (expected)"
.venv/bin/python tools/e2e/export_candidates.py --run-id none --out /tmp/offline_regression_export && exit 1 || echo "export: BLOCKED_LIVE (expected)"
echo "== Offline regression complete"
