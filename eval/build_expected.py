"""Write the expected curated rows for every case that has them into eval/expected_outcomes/<case>/<object>.csv.

The rows come from the independent reference implementation in eval/reference/, never from the fixture generator.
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

OUT = HERE / "expected_outcomes"


def cases() -> dict:
    return {k: v for k, v in json.loads((OUT / "case_outcomes.json").read_text()).items() if not k.startswith("_")}


def main(root: Path) -> None:
    for name, case in cases().items():
        impl = alternate if name == "alternate" else flagship
        for obj in case["expected_outputs"]:
            rows = impl.build_o01(root / case["fixture"]) if obj == "O01" else impl.build_o02(root / case["fixture"])
            write_rows(OUT / name / f"{obj}.csv", impl.O01_FIELDS if obj == "O01" else impl.O02_FIELDS, rows)
            print(f"{name}/{obj}: {len(rows)} rows")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent)
