import json
from decimal import Decimal
from pathlib import Path

import pytest

from eval import run_evaluation
from eval.mutations.mutate import MUTATIONS, mutate
from eval.reference import flagship
from eval.reference.common import q2

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "eval/expected_outcomes"
SCEN = json.loads((ROOT / "eval/scenarios.json").read_text())


def test_scenarios_point_at_real_fixtures():
    for name, sc in SCEN.items():
        if not name.startswith("_"):
            assert (ROOT / sc["fixture"] / "domd.xlsx").exists(), name


def test_expected_outcomes_are_current(tmp_path, monkeypatch):
    import eval.build_expected as be
    monkeypatch.setattr(be, "HERE", tmp_path)
    (tmp_path / "scenarios.json").write_text((ROOT / "eval/scenarios.json").read_text())
    be.main(ROOT)
    for p in EXP.rglob("*.csv"):
        assert p.read_text() == (tmp_path / "expected_outcomes" / p.relative_to(EXP)).read_text(), p


@pytest.mark.parametrize("path", sorted(EXP.rglob("*.csv")), ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_evaluator_accepts_identity_and_catches_every_mutation(path, tmp_path):
    scenario, obj = path.parent.name, path.stem
    key = run_evaluation.KEYS.get((scenario, obj)) or run_evaluation.KEYS[("*", obj)]
    assert run_evaluation.compare(path, path, key)["equal"]
    made = mutate(path, tmp_path)
    for m in MUTATIONS:
        assert not run_evaluation.compare(path, made[m], key)["equal"], m


def test_reference_rules():
    import datetime as dt
    assert flagship.age_years(dt.date(1980, 3, 15), dt.date(2026, 3, 15)) == 46
    assert flagship.age_years(dt.date(1980, 3, 15), dt.date(2026, 3, 14)) == 45
    assert q2(Decimal("0.005")) == Decimal("0.01")
    line = {"quantity": "2", "unit_price": "10.005", "billed_amount": "20.01", "paid_amount": "20.01"}
    assert not flagship.line_is_exception(line)
    assert flagship.line_is_exception({**line, "paid_amount": "20.02"})
    assert flagship.line_is_exception({**line, "quantity": "0", "billed_amount": "0.00", "paid_amount": "0.00"})


def test_flagship_reference_respects_filters():
    o1 = flagship.build_o01(ROOT / "_FIXTURES/flagship")
    o2 = flagship.build_o02(ROOT / "_FIXTURES/flagship")
    assert len({r["encounter_id"] for r in o1}) == len(o1)
    assert len({r["claim_id"] for r in o2}) == len(o2)
    assert all(r["claim_status"] != "VOID" for r in o2)
    assert all(r["patient_id"] == r["patient_id"].strip() for r in o1)
