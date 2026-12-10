"""Offline evaluator: compare candidate curated exports with the independent expected rows.

Usage:
  python eval/run_evaluation.py --case flagship [--candidates DIR] [--object O01]

DIR holds one CSV per object, named <object_id>.csv (for example O01.csv). Technical columns whose names
start with "_" are ignored. When an object has no candidate file the evaluator prints
"NOT_RUN — no candidate" for it rather than a pass or a fail.

Exit codes: 0 all compared objects equal, 1 a difference was found, 2 usage error, 3 nothing was compared.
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
EXPECTED = HERE / "expected_outcomes"
KEYS = {"O01": ["encounter_id"], "O02": ["claim_id"]}
NOT_RUN = "NOT_RUN — no candidate"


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
    kf = lambda r: tuple((r.get(k) or "") for k in key)  # noqa: E731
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


def evaluate(case: str, candidates: Path | None, objects: list[str] | None = None) -> dict[str, dict | str]:
    case_dir = EXPECTED / case
    expected = sorted(p.stem for p in case_dir.glob("O*.csv")) if case_dir.exists() else []
    out: dict[str, dict | str] = {}
    for obj in objects or expected:
        exp = case_dir / f"{obj}.csv"
        if not exp.exists():
            out[obj] = "NO_EXPECTED_ROWS — this case expects no curated output for the object"
            continue
        cand = candidates / f"{obj}.csv" if candidates else None
        out[obj] = compare(exp, cand, KEYS.get(obj, ["id"])) if cand and cand.exists() else NOT_RUN
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--case", required=True, help="case name, for example flagship or n06_line_rule_violation")
    ap.add_argument("--candidates", type=Path, help="folder with <object_id>.csv candidate exports")
    ap.add_argument("--object", action="append", help="limit to one object; repeatable")
    a = ap.parse_args(argv)
    cases = json.loads((EXPECTED / "case_outcomes.json").read_text())
    if a.case not in cases:
        print(f"unknown case {a.case}", file=sys.stderr)
        return 2
    results = evaluate(a.case, a.candidates, a.object)
    compared = 0
    differ = False
    for obj, res in results.items():
        if isinstance(res, str):
            print(f"{obj}: {res}")
            continue
        compared += 1
        differ |= not res["equal"]
        print(f"{obj}: {'PASS' if res['equal'] else 'DIFFERENT'}")
        print(json.dumps(res, indent=2))
    if not compared:
        return 3
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
