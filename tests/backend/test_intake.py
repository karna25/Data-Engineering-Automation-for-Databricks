from pathlib import Path

import pytest

from dbxauto.intake import run_intake

FX = Path(__file__).resolve().parents[2] / "sample-data"


def _intake(d: Path):
    return run_intake(d / "domd.xlsx", {p.name: p.read_bytes() for p in d.glob("*.csv")})


@pytest.mark.parametrize("name,layout,n_sources", [("flagship", "single_header", 4), ("alternate", "grouped_two_row", 5)])
def test_good_fixtures_have_two_objects(name, layout, n_sources):
    rep = _intake(FX / name)
    assert rep.n_objects == 2 and rep.scope == "in_scope"
    assert rep.findings == []
    assert rep.mapping_layout == layout
    assert len(rep.sources) == n_sources and all(s.declared and s.uploaded for s in rep.sources)
    assert all(o.mapping_rows > 0 for o in rep.objects)


def test_flagship_finds_objects_and_sources():
    rep = _intake(FX / "flagship")
    assert [o.object_id for o in rep.objects] == ["O01", "O02"]
    assert {s.file_name for s in rep.sources} == {"claims.csv", "claim_lines.csv", "patients.csv", "encounters.csv"}


def test_alternate_maps_the_lookup_table():
    rep = _intake(FX / "alternate")
    o1 = next(o for o in rep.objects if o.object_id == "O01")
    assert "visit_types" in o1.mapped_sources


@pytest.mark.parametrize("case,code", [
    ("n01_missing_column", "mapped_column_missing"),
    ("n03_broken_join_key", "condition_column_missing"),
    ("n07_workbook_csv_mismatch", "declared_source_missing"),
])
def test_structural_faults_are_errors(case, code):
    rep = _intake(FX / "negative" / case)
    assert code in {f.code for f in rep.findings if f.severity == "error"}


@pytest.mark.parametrize("case", ["n02_duplicate_key", "n04_bad_decimal", "n06_line_rule_violation", "n08_null_key"])
def test_data_faults_pass_intake(case):
    """Intake checks structure only; data faults are for planning, QA and the user to find."""
    rep = _intake(FX / "negative" / case)
    assert rep.scope == "in_scope" and not [f for f in rep.findings if f.severity == "error"]


def test_clarification_marker_is_labelled_not_interpreted():
    rep = _intake(FX / "negative/n05_ambiguous_rule")
    marks = [f for f in rep.findings if f.code == "clarification_marker"]
    assert marks and marks[0].severity == "warning" and marks[0].where == "Rules"


@pytest.mark.parametrize("case,n,scope", [
    ("s01_one_object", 1, "dev_slice_requires_approval"),
    ("s02_three_objects", 3, "outside_poc_scope"),
    ("s03_no_object_inventory", "unresolved", "needs_user_confirmation"),
])
def test_scope_cases(case, n, scope):
    rep = _intake(FX / "scope_cases" / case)
    assert rep.n_objects == n and rep.scope == scope


def test_intake_is_deterministic():
    assert _intake(FX / "flagship").to_dict() == _intake(FX / "flagship").to_dict()
