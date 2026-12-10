"""Model budget ledger and the pre-call worst-case check.

Prices are configuration, never assumed: until the model ID and its rates are confirmed at design
review, `Pricing` has no defaults and every check refuses (no paid calls are possible).
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .ledger import Ledger, now

MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class Pricing:
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    cache_read_per_mtok: Decimal | None = None
    cache_write_per_mtok: Decimal | None = None


@dataclass
class PreCallDecision:
    allowed: bool
    max_output_tokens: int
    worst_case_cost: Decimal
    available: Decimal
    reason: str


class BudgetRefused(Exception):
    pass


class ModelBudget:
    def __init__(self, ledger: Ledger, run_id: str, cap: Decimal, pricing: Pricing | None,
                 max_output_tokens: int = 15000, min_useful_output_tokens: int = 1024) -> None:
        self.ledger, self.run_id, self.cap, self.pricing = ledger, run_id, cap, pricing
        self.max_output, self.min_useful = max_output_tokens, min_useful_output_tokens

    def spent(self) -> Decimal:
        rows = self.ledger.all("SELECT estimated_cost FROM model_calls WHERE run_id = ?", (self.run_id,))
        return sum((Decimal(r["estimated_cost"]) for r in rows), Decimal("0"))

    def remaining(self) -> Decimal:
        return self.cap - self.spent()

    def pre_call(self, input_tokens: int, requested_output: int, reserve_for_others: Decimal = Decimal("0")) -> PreCallDecision:
        if self.pricing is None:
            return PreCallDecision(False, 0, Decimal("0"), Decimal("0"), "model pricing is not configured; paid calls are disabled")
        p = self.pricing
        available = self.remaining() - reserve_for_others
        req = min(requested_output, self.max_output)
        in_cost = Decimal(input_tokens) * p.input_per_mtok / MILLION
        worst = in_cost + Decimal(req) * p.output_per_mtok / MILLION
        if worst <= available:
            return PreCallDecision(True, req, worst, available, "fits remaining budget")
        fit = int((available - in_cost) * MILLION / p.output_per_mtok) if available > in_cost else 0
        if fit >= self.min_useful:
            lowered = in_cost + Decimal(fit) * p.output_per_mtok / MILLION
            return PreCallDecision(True, fit, lowered, available, f"output limit lowered from {req} to {fit}")
        return PreCallDecision(False, 0, worst, available, "no useful output limit fits; pause for approval or stop")

    def record(self, *, purpose: str, input_tokens: int, output_tokens: int, cache_read: int = 0, cache_write: int = 0,
               worst_case: Decimal | None = None, max_output_tokens: int | None = None) -> Decimal:
        if self.pricing is None:
            raise BudgetRefused("pricing not configured")
        p = self.pricing
        cost = (Decimal(input_tokens) * p.input_per_mtok + Decimal(output_tokens) * p.output_per_mtok
                + Decimal(cache_read) * (p.cache_read_per_mtok or p.input_per_mtok)
                + Decimal(cache_write) * (p.cache_write_per_mtok or p.input_per_mtok)) / MILLION
        self.ledger.execute(
            "INSERT INTO model_calls (run_id, at, purpose, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, estimated_cost, worst_case_cost, max_output_tokens)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (self.run_id, now(), purpose, input_tokens, output_tokens, cache_read, cache_write, str(cost),
             str(worst_case) if worst_case is not None else None, max_output_tokens))
        return cost
