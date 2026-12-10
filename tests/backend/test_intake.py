from pathlib import Path

import pytest

from dbxauto.intake import run_intake

FX = Path(__file__).resolve().parents[2] / "_FIXTURES"


def _intake(d: Path):
    return run_intake(d / "domd.xlsx", {p.name: p.read_bytes() for p in d.glob("*.csv")})


@pytest.mark.parametrize("name,layout", [("flagship", "grouped_two_row"), ("alternate", "single_header")])
def test_good_fixtures_have_two_objects(name, layout):
    rep = _intake(FX / name)
    assert rep.n_objects == 2 and rep.scope == "in_scope"
    assert not [f for f in rep.findings if f.severity == "error"]
    assert layout in str(rep.mapping_layout)


def test_flagship_finds_objects_and_sources():
    rep = _intake(FX / "flagship")
    assert [o.object_id for o in rep.objects] == ["O01", "O02"]
    assert {s.file_name for s in rep.sources} >= {"claims.csv", "claim_lines.csv", "patients.csv", "encounters.csv"}


@pytest.mark.parametrize("variant", ["v01_missing_column", "v02_wrong_join_key", "v06_schema_mismatch"])
def test_defective_variants_report_errors(variant):
    rep = _intake(FX / "variants" / variant)
    assert [f for f in rep.findings if f.severity == "error"], rep.to_dict()["findings"]


def test_missing_inventory_needs_confirmation():
    rep = _intake(FX / "variants" / "v08_no_object_inventory")
    assert rep.scope == "needs_user_confirmation"


def test_three_objects_is_outside_scope():
    rep = _intake(FX / "variants" / "v09_three_objects")
    assert rep.n_objects == 3 and rep.scope == "outside_poc_scope"


def test_intake_is_deterministic():
    a, b = _intake(FX / "flagship").to_dict(), _intake(FX / "flagship").to_dict()
    assert a == b
