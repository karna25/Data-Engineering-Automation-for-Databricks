"""Build the UI's mock catalog from the synthetic fixtures (names, sheets, columns, row counts, intake reports).

The mock frontend uses this so its sample data always matches sample-data/. It runs the real deterministic
intake and contract extraction; it never reads eval/.

Usage: python scripts/build_ui_mock_catalog.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))

from dbxauto.contracts import extract_contract  # noqa: E402
from dbxauto.intake import run_intake  # noqa: E402

BUNDLES = {
    "flagship": ("sample-data/flagship", "Flagship: clinic encounters and claims"),
    "alternate": ("sample-data/alternate", "Alternate: grouped-header workbook with a lookup sheet"),
    "s01_one_object": ("sample-data/scope_cases/s01_one_object", "One object (development slice)"),
    "s02_three_objects": ("sample-data/scope_cases/s02_three_objects", "Three objects (outside POC scope)"),
    "s03_no_object_inventory": ("sample-data/scope_cases/s03_no_object_inventory", "No object inventory"),
    "n07_workbook_csv_mismatch": ("sample-data/negative/n07_workbook_csv_mismatch", "Workbook and CSV names disagree"),
}


def main() -> None:
    out = {"_about": "Generated from sample-data by scripts/build_ui_mock_catalog.py. Sample data for the mock UI only.", "bundles": {}}
    for key, (rel, title) in BUNDLES.items():
        folder = ROOT / rel
        files = {p.name: p.read_bytes() for p in sorted(folder.glob("*.csv"))}
        rep = run_intake(folder / "domd.xlsx", files).to_dict()
        contracts = {}
        for o in rep["objects"]:
            try:
                contracts[o["object_id"]] = extract_contract(folder / "domd.xlsx", o["object_id"]).to_dict()
            except KeyError:
                pass
        out["bundles"][key] = {
            "title": title,
            "workbook": {"name": "domd.xlsx", "size": (folder / "domd.xlsx").stat().st_size},
            "files": [{"name": n, "size": len(b)} for n, b in files.items()],
            "intake": rep,
            "contracts": contracts,
        }
    dest = ROOT / "app/frontend/src/mock/catalog.json"
    dest.write_text(json.dumps(out, indent=1, default=str) + "\n", encoding="utf-8")
    print(f"wrote {dest.relative_to(ROOT)} ({len(out['bundles'])} bundles)")


if __name__ == "__main__":
    main()
