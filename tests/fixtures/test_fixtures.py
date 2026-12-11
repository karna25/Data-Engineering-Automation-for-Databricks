"""Fixture integrity: reproducible generation, workbook/CSV agreement, one fault per negative case, no leakage."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
FX = ROOT / "sample-data"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


gen = _load("generate_synthetic_fixtures", ROOT / "scripts/generate_synthetic_fixtures.py")
val = _load("validate_synthetic_fixtures", ROOT / "scripts/validate_synthetic_fixtures.py")


def cells(path):
    wb = load_workbook(path, data_only=True)
    return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}


def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_regeneration_is_identical(tmp_path):
    gen.main(tmp_path)
    for p in FX.rglob("*"):
        other = tmp_path / "sample-data" / p.relative_to(FX)
        if p.suffix == ".csv":
            assert p.read_bytes() == other.read_bytes(), p
        elif p.suffix == ".xlsx":
            assert cells(p) == cells(other), p  # .xlsx bytes embed a timestamp; compare cell contents
    assert json.loads((FX / "fixture_manifest.json").read_text()) == json.loads((tmp_path / "sample-data/fixture_manifest.json").read_text())


def test_validator_passes():
    report = val.run(ROOT)
    assert val.check(report) == []


@pytest.mark.parametrize("table,lo,hi", [("patients", 10, 30), ("encounters", 10, 30), ("claims", 10, 30), ("claim_lines", 10, 30)])
def test_flagship_is_small_enough_to_check_by_hand(table, lo, hi):
    assert lo <= len(rows(FX / "flagship" / f"{table}.csv")) <= hi


def test_alternate_shape():
    files = sorted(p.stem for p in (FX / "alternate").glob("*.csv"))
    assert len(files) in (3, 5) and len(files) != 4
    wb = load_workbook(FX / "alternate/domd.xlsx", read_only=True)
    assert {"O01 Mapping", "O02 Mapping", "Lookups"} <= set(wb.sheetnames)
    first_two = list(wb["O01 Mapping"].iter_rows(max_row=2, values_only=True))
    assert first_two[0][0] == "TARGET" and "SOURCE" in first_two[0] and first_two[1][0] == "Target Field"


def test_flagship_layout_is_different_from_alternate():
    wb = load_workbook(FX / "flagship/domd.xlsx", read_only=True)
    assert "Mappings" in wb.sheetnames and not any(s.endswith(" Mapping") for s in wb.sheetnames)


def test_lookup_values_are_in_a_source_csv():
    sheet = cells(FX / "alternate/domd.xlsx")["Lookups"][1:]
    csv_rows = {(r["visit_type"], r["description"]) for r in rows(FX / "alternate/visit_types.csv")}
    assert {(r[1], r[2]) for r in sheet} == csv_rows


def test_required_realism_is_present():
    enc = rows(FX / "flagship/encounters.csv")
    lines = rows(FX / "flagship/claim_lines.csv")
    pats = rows(FX / "flagship/patients.csv")
    assert any(e["patient_id"] != e["patient_id"].strip() for e in enc)           # stray spaces
    assert any(e["is_deleted"] == "Y" for e in enc)                                  # soft deletes
    assert any("-" in e["encounter_id"].split("-", 1)[1] for e in enc)              # hyphenated suffix
    assert any(p["postal_code"].startswith("0") for p in pats)                       # leading zeros
    assert any('"' in e["chief_complaint"] and "," in e["chief_complaint"] for e in enc)  # CSV quoting
    assert any(len(x["unit_price"].split(".")[1]) == 3 for x in lines)               # sub-cent prices
    claims_with_lines = [c for c in {x["claim_id"].strip() for x in lines}]
    assert max(sum(1 for x in lines if x["claim_id"].strip() == c) for c in claims_with_lines) >= 3  # one-to-many


def test_nothing_in_fixtures_reveals_expected_results():
    assert val.leakage(ROOT) == []
    for p in FX.rglob("*.csv"):
        assert "expected" not in p.read_text(encoding="utf-8").lower(), p
    readme = (FX / "README.md").read_text().lower()
    assert "qa_passed" not in readme and "partial_success" not in readme
