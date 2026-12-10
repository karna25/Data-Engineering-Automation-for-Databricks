import csv
import filecmp
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FX = ROOT / "_FIXTURES"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _load("generate_fixtures", ROOT / "tools/fixtures/generate_fixtures.py")
val = _load("validate_fixtures", ROOT / "tools/fixtures/validate_fixtures.py")


def rows(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def test_committed_fixtures_match_generator(tmp_path):
    gen.main(tmp_path)
    for csv_path in FX.rglob("*.csv"):
        other = tmp_path / "_FIXTURES" / csv_path.relative_to(FX)
        assert filecmp.cmp(csv_path, other, shallow=False), csv_path


@pytest.mark.parametrize("name", ["flagship", "alternate"])
def test_good_fixtures_are_self_consistent(name):
    assert val.validate(FX / name) == []


@pytest.mark.parametrize("variant,finding", [
    ("v01_missing_column", "mapped column missing: claim_lines.paid_amount"),
    ("v02_wrong_join_key", "join references missing column: encounters.patient_ref"),
    ("v06_schema_mismatch", "mapped column missing: claims.claim_id"),
    ("v08_no_object_inventory", "no object inventory: N unresolved"),
    ("v09_three_objects", "object count 3: outside two-object scope"),
])
def test_variants_show_their_defect(variant, finding):
    assert finding in val.validate(FX / "variants" / variant)


def test_flagship_keys_unique_and_lines_reference_claims():
    for table, key in [("patients", ["patient_id"]), ("encounters", ["encounter_id"]), ("claims", ["claim_id"]),
                       ("claim_lines", ["claim_id", "line_number"])]:
        keys = [tuple(r[k] for k in key) for r in rows(FX / "flagship" / f"{table}.csv")]
        assert len(keys) == len(set(keys)), table
    claim_ids = {r["claim_id"] for r in rows(FX / "flagship/claims.csv")}
    assert {r["claim_id"] for r in rows(FX / "flagship/claim_lines.csv")} <= claim_ids


def test_flagship_contains_its_data_traps():
    enc = rows(FX / "flagship/encounters.csv")
    pat = rows(FX / "flagship/patients.csv")
    lines = rows(FX / "flagship/claim_lines.csv")
    claims = rows(FX / "flagship/claims.csv")
    assert any(r["patient_id"] != r["patient_id"].strip() for r in enc)
    assert any(r["postal_code"].startswith("0") for r in pat)
    assert any(r["is_deleted"] == "Y" for r in enc) and any(r["is_deleted"] == "Y" for r in pat)
    assert any(r["encounter_type_code"] not in {"IP", "OP", "ER"} for r in enc)
    assert any(r["claim_status"] == "VOID" for r in claims)
    assert any(r["is_void"] == "Y" for r in lines)
    assert any(len(r["unit_price"].split(".")[-1]) == 3 for r in lines)
    assert {r["claim_id"] for r in claims} - {r["claim_id"] for r in lines}


def test_fixtures_contain_no_expected_results():
    for p in FX.rglob("*.csv"):
        text = p.read_text(encoding="utf-8").lower()
        assert "expected" not in text, p
    assert not list(FX.rglob("*expected*"))
