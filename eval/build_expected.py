"""Compute expected curated outputs for every fixture into eval/expected_outcomes/.

Usage: python eval/build_expected.py [repo_root]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from eval.reference import alternate, flagship  # noqa: E402
from eval.reference.common import write_rows  # noqa: E402


def main(root: Path) -> None:
    scenarios = json.loads((HERE / "scenarios.json").read_text())
    out_root = HERE / "expected_outcomes"
    for name, sc in scenarios.items():
        if name.startswith("_") or not sc.get("expected_outputs"):
            continue
        src = root / sc["fixture"]
        impl = alternate if name == "alternate" else flagship
        wanted = sc["expected_outputs"]
        objects = ["O01", "O02"] if wanted is True else [wanted.split()[0]]
        for obj in objects:
            rows = impl.build_o01(src) if obj == "O01" else impl.build_o02(src)
            fields = impl.O01_FIELDS if obj == "O01" else impl.O02_FIELDS
            write_rows(out_root / name / f"{obj}.csv", fields, rows)
            print(f"{name}/{obj}: {len(rows)} rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent)
