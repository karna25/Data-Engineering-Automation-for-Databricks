"""Expected outcomes and the offline evaluator."""
import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import pytest

from eval import run_evaluation
from eval.mutations.mutate import MUTATIONS, mutate
from eval.reference import common, flagship

ROOT = Path(__file__).resolve().parents[2]
EXP = ROOT / "eval/expected_outcomes"
CASES = {k: v for k, v in json.loads((EXP / "case_outcomes.json").read_text()).items() if not k.startswith("_")}


def by_key(rows, key):
    return {r[key]: r for r in rows}


def test_every_fixture_has_an_outcome_and_vice_versa():
    folders = {"flagship", "alternate"} | {p.name for g in ("negative", "scope_cases") for p in (ROOT / "sample-data" / g).iterdir()}
    assert folders == set(CASES)
    for name, c in CASES.items():
        assert (ROOT / c["fixture"] / "domd.xlsx").exists(), name


def test_expected_files_match_the_reference(tmp_path, monkeypatch):
    import eval.build_expected as be
    (tmp_path / "case_outcomes.json").write_text((EXP / "case_outcomes.json").read_text())
    monkeypatch.setattr(be, "OUT", tmp_path)
    be.main(ROOT)
    produced = sorted(p.relative_to(tmp_path) for p in tmp_path.glob("*/O*.csv"))
    assert produced == sorted(p.relative_to(EXP) for p in EXP.glob("*/O*.csv"))
    for rel in produced:
        assert (EXP / rel).read_text() == (tmp_path / rel).read_text(), rel


def test_hand_checked_flagship_values():
    """Values worked out by hand from the Rules sheet, independent of the reference code."""
    o1 = by_key(flagship.build_o01(ROOT / "sample-data/flagship"), "encounter_id")
    o2 = by_key(flagship.build_o02(ROOT / "sample-data/flagship"), "claim_id")
    assert len(o1) == 18 and "ENC-0015" not in o1 and "ENC-0016" not in o1
    assert o1["ENC-0005"]["patient_age_years"] == 15 and o1["ENC-0006"]["patient_age_years"] == 16
    assert o1["ENC-0011"]["patient_age_years"] == 25                       # 29 Feb birthday not yet reached on 28 Feb
    assert o1["ENC-0003"]["patient_full_name"] == "Marrow, Bex"            # leading space trimmed
    assert o1["ENC-0007"]["patient_match_flag"] == "N"                     # deleted patient
    assert o1["ENC-0018"]["patient_id"] is None
    assert o1["ENC-0004"]["length_of_stay_days"] == 0 and o1["ENC-0017"]["length_of_stay_days"] is None
    assert o1["ENC-0012"]["encounter_type_code"] == "OP" and o1["ENC-0013"]["encounter_type_code"] == "UNK"
    assert o1["ENC-0001"]["encounter_key"] == "FAC01:ENC-0001"
    assert len(o2) == 14 and "CLM-00005" not in o2
    assert o2["CLM-00004"]["reconciliation_status"] == "MISMATCH"
    assert o2["CLM-00006"]["line_count"] == 0 and o2["CLM-00006"]["billed_amount_total"] == Decimal("0.00")
    assert o2["CLM-00007"]["billed_amount_total"] == Decimal("2400.00")   # keys with spaces still join
    assert o2["CLM-00009"]["outstanding_amount"] == Decimal("-4.70")
    assert o2["CLM-00010"]["has_line_exception"] == "Y" and o2["CLM-00010"]["reconciliation_status"] == "BALANCED"
    assert o2["CLM-00012"]["line_count"] == 1                              # void line ignored
    assert o2["CLM-00014"]["header_billed_total"] == Decimal("1000.00")    # thousands separator
    assert sum(r["has_line_exception"] == "Y" for r in o2.values()) == 3


def test_line_rule_case_differs_only_at_the_violating_claim():
    base = by_key(flagship.build_o02(ROOT / "sample-data/flagship"), "claim_id")
    n06 = by_key(flagship.build_o02(ROOT / "sample-data/negative/n06_line_rule_violation"), "claim_id")
    diff = {k for k in base if base[k] != n06[k]}
    assert diff == {"CLM-00002"} and n06["CLM-00002"]["has_line_exception"] == "Y"
    assert n06["CLM-00002"]["reconciliation_status"] == "BALANCED"


def test_reference_refuses_the_bad_decimal():
    with pytest.raises(ValueError):
        flagship.build_o02(ROOT / "sample-data/negative/n04_bad_decimal")


def test_reference_helpers():
    assert common.age_years(dt.date(2000, 2, 29), dt.date(2026, 2, 28)) == 25
    assert common.age_years(dt.date(2000, 2, 29), dt.date(2028, 2, 29)) == 28
    assert common.q2(Decimal("37.515")) == Decimal("37.52")
    assert common.dec("1,000.00") == Decimal("1000.00")


@pytest.mark.parametrize("path", sorted(EXP.glob("*/O*.csv")), ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_evaluator_accepts_identity_and_catches_every_mutation(path, tmp_path):
    key = run_evaluation.KEYS[path.stem]
    assert run_evaluation.compare(path, path, key)["equal"]
    made = mutate(path, tmp_path)
    for m in MUTATIONS:
        assert not run_evaluation.compare(path, made[m], key)["equal"], m


def test_evaluator_catches_a_changed_value(tmp_path, capsys):
    src = (EXP / "flagship/O02.csv").read_text()
    (tmp_path / "O02.csv").write_text(src.replace("CLM-00004,ENC-0004,PAY-C,PARTIAL,2,845.75", "CLM-00004,ENC-0004,PAY-C,PARTIAL,2,845.25"))
    assert run_evaluation.main(["--case", "flagship", "--candidates", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "O01: NOT_RUN — no candidate" in out and "O02: DIFFERENT" in out and '"column": "billed_amount_total"' in out


def test_evaluator_reports_not_run(capsys, tmp_path):
    assert run_evaluation.main(["--case", "flagship"]) == 3
    assert capsys.readouterr().out.count("NOT_RUN — no candidate") == 2
    assert run_evaluation.main(["--case", "n01_missing_column", "--candidates", str(tmp_path)]) == 3
