"""Validate the synthetic fixtures: workbook and CSVs agree, keys are unique where they should be, money values
parse as exact decimals, lookups match, and the expected outputs in eval/ have exactly one row per business key.

This is an offline developer tool. It reads eval/ to check the expected outputs; runtime code never does.

Usage: python scripts/validate_synthetic_fixtures.py [repo_root]
Exit code 0 when the flagship and alternate datasets are clean and every negative and scope case shows
exactly the fault it was built to contain.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
MONEY = re.compile(r"^-?\d{1,3}(,\d{3})*(\.\d+)?$|^-?\d+(\.\d+)?$")

# Business keys of each source table (trimmed before comparison).
SOURCE_KEYS = {
    "patients": ["patient_id"], "encounters": ["encounter_id"], "claims": ["claim_id"], "claim_lines": ["claim_id", "line_number"],
    "members": ["member_id"], "visits": ["visit_id"], "visit_types": ["visit_type"], "claim_headers": ["claim_no"],
    "claim_details": ["claim_no", "seq"],
}
DECIMAL_COLUMNS = {
    "claims": ["billed_total_reported"], "claim_lines": ["quantity", "unit_price", "billed_amount", "paid_amount"],
    "claim_headers": ["total_billed_reported"], "claim_details": ["units", "rate", "charge", "payment"],
}
OBJECT_SHEETS = {"objects", "object register", "object inventory", "object list"}
SOURCE_SHEETS = {"sources", "source register", "source inventory", "source list"}
EXPECTED_KEYS = {"O01": "encounter_id", "O02": "claim_id"}

# What each negative and scope case must show (validator finding codes).
CASE_FAULTS = {
    "n01_missing_column": {"missing_mapped_column"},
    "n02_duplicate_key": {"duplicate_key"},
    "n03_broken_join_key": {"condition_column_missing"},
    "n04_bad_decimal": {"bad_decimal"},
    "n05_ambiguous_rule": {"clarification_marker"},
    "n06_line_rule_violation": set(),  # a semantic fault: only the expected outputs reveal it
    "n07_workbook_csv_mismatch": {"declared_source_missing", "undeclared_file"},
    "n08_null_key": {"null_key"},
    "s01_one_object": {"object_count_1"},
    "s02_three_objects": {"object_count_3"},
    "s03_no_object_inventory": {"no_object_inventory"},
}


@dataclass(frozen=True)
class Issue:
    code: str
    where: str
    detail: str


def read_csv(path: Path) -> tuple[list[str], list[dict], list[Issue]]:
    text = path.read_bytes().decode("utf-8")
    rows = list(csv.reader(io.StringIO(text, newline="")))
    issues = []
    header = rows[0] if rows else []
    if len(set(header)) != len(header):
        issues.append(Issue("duplicate_header", path.name, "repeated column names"))
    for i, r in enumerate(rows[1:], start=2):
        if len(r) != len(header):
            issues.append(Issue("ragged_row", path.name, f"line {i} has {len(r)} fields, header has {len(header)}"))
    return header, [dict(zip(header, r)) for r in rows[1:]], issues


def _records(ws) -> list[dict]:
    rows = [r for r in ws.iter_rows(values_only=True)]
    for i, r in enumerate(rows[:10]):
        cells = [str(c).strip().lower() if c is not None else "" for c in r]
        if any(c in ("target field", "object id", "file name") for c in cells):
            names = [str(c).strip() if c is not None else "" for c in r]
            return [{n: ("" if v is None else str(v).strip()) for n, v in zip(names, row) if n} for row in rows[i + 1:] if any(v not in (None, "") for v in row)]
    return []


def validate_folder(folder: Path) -> list[Issue]:
    issues: list[Issue] = []
    wb = load_workbook(folder / "domd.xlsx", data_only=True)
    titles = {ws.title.lower(): ws for ws in wb.worksheets}
    csvs = {p.stem: p for p in folder.glob("*.csv")}
    tables: dict[str, tuple[list[str], list[dict]]] = {}
    for name, p in csvs.items():
        h, rows, iss = read_csv(p)
        tables[name] = (h, rows)
        issues += iss

    obj_ws = next((titles[t] for t in titles if t in OBJECT_SHEETS), None)
    if obj_ws is None:
        issues.append(Issue("no_object_inventory", "workbook", "no object inventory sheet"))
        objects: list[str] = []
    else:
        objects = [r.get("Object ID", "") for r in _records(obj_ws) if r.get("Object ID")]
        if len(objects) != 2:
            issues.append(Issue(f"object_count_{len(objects)}", obj_ws.title, ", ".join(objects)))

    src_ws = next((titles[t] for t in titles if t in SOURCE_SHEETS), None)
    declared = {r["File Name"] for r in _records(src_ws) if r.get("File Name")} if src_ws else set()
    for f in sorted(declared - {p.name for p in csvs.values()}):
        issues.append(Issue("declared_source_missing", f, "declared in the source inventory but not present"))
    for f in sorted({p.name for p in csvs.values()} - declared):
        issues.append(Issue("undeclared_file", f, "present but not in the source inventory"))

    for ws in wb.worksheets:
        mapping = ws.title.lower() == "mappings" or ws.title.lower().endswith(" mapping")
        for rec in _records(ws) if mapping else []:
            st, sf = rec.get("Source Table", ""), rec.get("Source Field", "")
            if st and st != "N/A" and st in tables:
                for col in [c.strip() for c in sf.split(";") if c.strip() and c.strip() != "N/A"]:
                    if col not in tables[st][0]:
                        issues.append(Issue("missing_mapped_column", ws.title, f"{st}.{col}"))
            cond = rec.get("Join / Filter Condition", "")
            for t, c in re.findall(r"([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)", cond):
                if t in tables and c not in tables[t][0]:
                    issues.append(Issue("condition_column_missing", ws.title, f"{t}.{c}"))
        for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
            if any(isinstance(v, str) and "REQUIRES_HUMAN_CLARIFICATION" in v for v in row):
                issues.append(Issue("clarification_marker", ws.title, f"row {i}"))

    for t, (header, rows) in tables.items():
        key = SOURCE_KEYS.get(t)
        if key and all(k in header for k in key):
            seen: set[tuple] = set()
            for r in rows:
                k = tuple(r[c].strip() for c in key)
                if any(not v for v in k):
                    issues.append(Issue("null_key", f"{t}.csv", f"blank {'+'.join(key)}"))
                elif k in seen:
                    issues.append(Issue("duplicate_key", f"{t}.csv", "+".join(k)))
                seen.add(k)
        for col in DECIMAL_COLUMNS.get(t, []):
            for r in rows:
                v = r.get(col, "")
                if col in header and v != "" and not MONEY.match(v):
                    issues.append(Issue("bad_decimal", f"{t}.{col}", repr(v)))

    if "lookups" in titles and "visit_types" in tables:
        sheet = {(r["Code"], r["Description"]) for r in _lookup_rows(titles["lookups"])}
        file = {(r["visit_type"], r["description"]) for r in tables["visit_types"][1]}
        if sheet != file:
            issues.append(Issue("lookup_mismatch", "Lookups", "sheet and visit_types.csv differ"))
    return issues


def _lookup_rows(ws) -> list[dict]:
    rows = list(ws.iter_rows(values_only=True))
    head = [str(c) for c in rows[0]]
    return [dict(zip(head, [str(v) for v in r])) for r in rows[1:]]


def validate_expected(root: Path) -> list[Issue]:
    issues = []
    for p in sorted((root / "eval" / "expected_outcomes").glob("*/O*.csv")):
        key = EXPECTED_KEYS[p.stem]
        _, rows, iss = read_csv(p)
        issues += iss
        keys = [r[key] for r in rows]
        if any(not k for k in keys):
            issues.append(Issue("expected_null_key", str(p.relative_to(root)), key))
        if len(keys) != len(set(keys)):
            issues.append(Issue("expected_duplicate_key", str(p.relative_to(root)), key))
    return issues


def leakage(root: Path) -> list[Issue]:
    """Nothing under sample-data may carry an expected result."""
    issues = []
    fx = root / "sample-data"
    expected_lines = set()
    for p in (root / "eval" / "expected_outcomes").glob("*/O*.csv"):
        expected_lines.update(line for line in p.read_text(encoding="utf-8").splitlines()[1:])
    for p in fx.rglob("*"):
        if p.suffix == ".csv":
            if p.stem.upper().startswith("O0") or "expected" in p.name.lower():
                issues.append(Issue("expected_file_in_fixtures", str(p.relative_to(root)), p.name))
            for line in p.read_text(encoding="utf-8").splitlines():
                if line in expected_lines:
                    issues.append(Issue("expected_row_in_fixtures", str(p.relative_to(root)), line[:60]))
    return issues


def run(root: Path = ROOT) -> dict:
    fx = root / "sample-data"
    report: dict = {"datasets": {}, "cases": {}, "expected": [], "leakage": []}
    for name in ("flagship", "alternate"):
        report["datasets"][name] = validate_folder(fx / name)
    for group in ("negative", "scope_cases"):
        for folder in sorted((fx / group).iterdir()):
            report["cases"][folder.name] = validate_folder(folder)
    report["expected"] = validate_expected(root)
    report["leakage"] = leakage(root)
    return report


def check(report: dict) -> list[str]:
    problems = []
    for name, issues in report["datasets"].items():
        problems += [f"{name}: unexpected {i.code} at {i.where} ({i.detail})" for i in issues]
    for name, issues in report["cases"].items():
        got = {i.code for i in issues}
        want = CASE_FAULTS.get(name)
        if want is None:
            problems.append(f"{name}: no expected fault registered")
        elif got != want:
            problems.append(f"{name}: expected findings {sorted(want)}, got {sorted(got)}")
    problems += [f"expected outputs: {i.code} at {i.where}" for i in report["expected"]]
    problems += [f"leakage: {i.code} at {i.where}" for i in report["leakage"]]
    return problems


def main(root: Path = ROOT) -> int:
    report = run(root)
    for name, issues in report["datasets"].items():
        print(f"[dataset] {name}: {'clean' if not issues else ', '.join(sorted({i.code for i in issues}))}")
    for name, issues in report["cases"].items():
        codes = sorted({i.code for i in issues})
        print(f"[case] {name}: {', '.join(codes) if codes else 'no structural finding'}")
    n_exp = len(list((root / 'eval' / 'expected_outcomes').glob('*/O*.csv')))
    print(f"[expected] {n_exp} expected output files, one row per key: {'yes' if not report['expected'] else 'NO'}")
    print(f"[leakage] expected results under sample-data: {'none' if not report['leakage'] else len(report['leakage'])}")
    problems = check(report)
    for p in problems:
        print("PROBLEM:", p)
    print("RESULT:", "PASS" if not problems else f"FAIL ({len(problems)})")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT))
