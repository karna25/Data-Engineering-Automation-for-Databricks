"""Offline evaluator: compare a curated object export with the independent expected outcome.

Usage:
  python eval/run_evaluation.py --scenario flagship --object O01 --actual path/to/curated_O01.csv [--key encounter_id]

The actual file is a CSV export of the curated table (technical columns starting with "_" are ignored).
Exit code 0 when equal, 1 when differences are found, 2 on usage errors.
Never import this module or read eval/ from runtime code.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

HERE = Path(__file__).resolve().parent
KEYS = {("alternate", "O01"): ["loan_id"], ("alternate", "O02"): ["member_id"], ("*", "O01"): ["encounter_id"], ("*", "O02"): ["claim_id"]}


def norm(v: str | None) -> object:
    if v is None or v == "":
        return None
    try:
        return Decimal(v)
    except InvalidOperation:
        return v


def load(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        return [c for c in (r.fieldnames or []) if not c.startswith("_")], list(r)


def compare(expected: Path, actual: Path, key: list[str], sample: int = 10) -> dict:
    exp_cols, exp_rows = load(expected)
    act_cols, act_rows = load(actual)
    result = {"expected_rows": len(exp_rows), "actual_rows": len(act_rows),
              "missing_columns": sorted(set(exp_cols) - set(act_cols)), "extra_columns": sorted(set(act_cols) - set(exp_cols))}
    kf = lambda r: tuple(r.get(k, "") for k in key)  # noqa: E731
    exp = {kf(r): r for r in exp_rows}
    act: dict = {}
    dups = []
    for r in act_rows:
        if kf(r) in act:
            dups.append(kf(r))
        act[kf(r)] = r
    result["duplicate_keys"] = [list(k) for k in dups[:sample]]
    result["duplicate_key_count"] = len(dups)
    missing = sorted(set(exp) - set(act))
    extra = sorted(set(act) - set(exp))
    result["missing_rows"], result["missing_row_count"] = [list(k) for k in missing[:sample]], len(missing)
    result["extra_rows"], result["extra_row_count"] = [list(k) for k in extra[:sample]], len(extra)
    mism = []
    for k in sorted(set(exp) & set(act)):
        for c in exp_cols:
            if c in act_cols and norm(exp[k][c]) != norm(act[k].get(c)):
                mism.append({"key": list(k), "column": c, "expected": exp[k][c], "actual": act[k].get(c)})
    result["value_mismatch_count"] = len(mism)
    result["value_mismatches"] = mism[:sample]
    result["equal"] = not (result["missing_columns"] or result["extra_columns"] or dups or missing or extra or mism)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenario", required=True)
    ap.add_argument("--object", required=True, choices=["O01", "O02"])
    ap.add_argument("--actual", required=True, type=Path)
    ap.add_argument("--key", nargs="*")
    a = ap.parse_args(argv)
    expected = HERE / "expected_outcomes" / a.scenario / f"{a.object}.csv"
    if not expected.exists():
        print(f"no expected outcome for {a.scenario}/{a.object}", file=sys.stderr)
        return 2
    key = a.key or KEYS.get((a.scenario, a.object)) or KEYS[("*", a.object)]
    res = compare(expected, a.actual, key)
    print(json.dumps(res, indent=2))
    return 0 if res["equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
