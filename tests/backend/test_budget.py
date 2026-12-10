from decimal import Decimal

import pytest

from dbxauto.budget import BudgetRefused, ModelBudget, Pricing
from dbxauto.ledger import Ledger

P = Pricing(input_per_mtok=Decimal("3"), output_per_mtok=Decimal("15"))


def test_no_pricing_means_no_paid_calls(tmp_path):
    b = ModelBudget(Ledger(tmp_path / "l.sqlite"), "r1", Decimal("5"), None)
    assert not b.pre_call(1000, 1000).allowed
    with pytest.raises(BudgetRefused):
        b.record(purpose="x", input_tokens=1, output_tokens=1)


def test_fits_then_lowers_then_refuses(tmp_path):
    b = ModelBudget(Ledger(tmp_path / "l.sqlite"), "r1", Decimal("5"), P)
    d = b.pre_call(10_000, 20_000)
    assert d.allowed and d.max_output_tokens == 15_000
    b.record(purpose="plan", input_tokens=0, output_tokens=320_000)  # $4.80
    d = b.pre_call(10_000, 15_000)  # $0.03 input, $0.17 left for output
    assert d.allowed and 1024 <= d.max_output_tokens < 15_000
    assert d.worst_case_cost <= Decimal("0.20")
    b.record(purpose="plan", input_tokens=0, output_tokens=12_000)
    assert not b.pre_call(10_000, 15_000).allowed
