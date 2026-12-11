"""Deterministic export of a run's curated tables for the independent offline evaluator (Phase 7).

This is a trusted testing step, not an agent tool and not a model call. It reads each approved object's curated table
as the orchestrator principal and writes `<object_id>.csv` plus `candidate.json` to a folder outside every path the
runtime can read. The evaluator (`eval/run_evaluation.py`) is then run separately; its results go into the Phase 7
docs only, never back into a run or a prompt.

Usage (live, once authorized):
  python tools/e2e/export_candidates.py --run-id r20261211abcd --out /path/outside/the/repo/exports/r20261211abcd

With the fake workspace the tables exist only inside the backend process, so tests call `export_run` in-process.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "app" / "backend"))

from dbxauto.ids import run_schemas  # noqa: E402
from dbxauto.ledger import now  # noqa: E402

FORMAT_VERSION = "1.0"


class ExportRefused(Exception):
    pass


def _forbidden_roots(manager) -> list[Path]:
    """Places the runtime reads or serves: an export there could reach a prompt or a tool."""
    return [Path(manager.s.data_dir).resolve(), REPO / "app", REPO / "_ENGINEERING_KB", REPO / "_FIXTURES", REPO / "eval",
            REPO / "docs"]


def _check_out_dir(manager, out_dir: Path) -> Path:
    out = out_dir.resolve()
    for root in _forbidden_roots(manager):
        if out == root or root in out.parents:
            raise ExportRefused(f"export folder {out} is inside {root}, which the runtime can read")
    return out


def export_run(manager, run_id: str, out_dir: Path | str, case: str | None = None) -> dict:
    """Write one CSV per approved object and a descriptor. Returns the descriptor."""
    out = _check_out_dir(manager, Path(out_dir))
    run = manager.run(run_id)
    env = json.loads(run["approval_json"] or "{}")
    if not env:
        raise ExportRefused("the run was never approved, so it has no curated output")
    targets = {o["object_id"]: o.get("target_table") for o in manager.intake(run_id).get("objects", [])}
    curated = run_schemas(manager.s.catalog, run_id)["curated"]
    out.mkdir(parents=True, exist_ok=True)
    objects = []
    for oid in env["object_ids"]:
        state = manager.obj(run_id, oid)["state"]
        table = f"{curated}.{targets.get(oid)}"
        entry = {"object_id": oid, "table": table, "object_state": state}
        if not targets.get(oid) or not manager.client.table_exists(table):
            entry.update({"status": "NO_TABLE", "file": None})
            objects.append(entry)
            continue
        rows = manager.client.read_table(table, as_principal=manager.s.orchestrator_id)
        cols: list[str] = []
        for r in rows:
            cols += [c for c in r if c not in cols]
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        data = buf.getvalue().encode("utf-8")
        (out / f"{oid}.csv").write_bytes(data)
        entry.update({"status": "EXPORTED", "file": f"{oid}.csv", "rows": len(rows), "columns": cols,
                      "sha256": hashlib.sha256(data).hexdigest()})
        objects.append(entry)
    descriptor = {"format_version": FORMAT_VERSION, "run_id": run_id, "case": case, "run_status": run["status"],
                  "evidence": "MOCK (fake workspace)" if manager.synthetic else "LIVE",
                  "read_as": manager.s.orchestrator_id, "exported_at": now(), "objects": objects}
    (out / "candidate.json").write_text(json.dumps(descriptor, indent=2), encoding="utf-8")
    return descriptor


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--case", default=None, help="evaluator case name, for example flagship")
    a = ap.parse_args(argv)
    from dbxauto.envfile import bootstrap
    bootstrap(create=False, echo=lambda line: print(f"[config] {line}", file=sys.stderr))
    from dbxauto.config import Settings
    from dbxauto.databricks.client import LiveDisabled
    from dbxauto.databricks.live import LiveDatabricks
    from dbxauto.runs import RunManager
    s = Settings()
    try:
        client = LiveDatabricks(s)
    except LiveDisabled as e:
        print(f"BLOCKED_LIVE: {e}. Fake-workspace tables exist only inside the backend process.", file=sys.stderr)
        return 2
    d = export_run(RunManager(s, client), a.run_id, a.out, a.case)  # pragma: no cover - live only
    print(json.dumps(d, indent=2))  # pragma: no cover
    return 0  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
