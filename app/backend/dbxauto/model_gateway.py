"""Claude model gateway: approval gate, pre-call worst-case budget hold, usage accounting and truncation handling.

The gateway talks to Claude through a `ModelTransport`. `AnthropicTransport` uses the official SDK and is only
constructed when paid calls are enabled in the process environment. Tests use a scripted transport, so no
offline test can make a paid call by accident.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from .budget import MILLION, ModelBudget, Pricing
from .config import PRICE_TABLE_VERSION, PRICES, Settings
from .ledger import now
from .runs import RunError, RunManager


class BlockedLive(RuntimeError):
    """Raised when a paid call is needed but paid calls are not enabled or not configured."""


class BudgetExhausted(RuntimeError):
    pass


@dataclass
class Block:
    """A content block in the shape the harness needs (text or tool_use)."""
    type: str
    text: str = ""
    id: str = ""
    name: str = ""
    input: dict = field(default_factory=dict)

    def to_param(self) -> dict:
        if self.type == "tool_use":
            return {"type": "tool_use", "id": self.id, "name": self.name, "input": self.input}
        return {"type": "text", "text": self.text}


@dataclass
class ModelResponse:
    content: list[Block]
    stop_reason: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    request_id: str | None = None
    model: str = ""


class ModelTransport(Protocol):
    provenance: str  # "live" for the real API, "mock" for test doubles

    def count_tokens(self, request: dict) -> int: ...
    def create(self, request: dict) -> ModelResponse: ...


class AnthropicTransport:
    """The real Claude API through the official SDK. Credentials come from the environment or a sign-in profile."""
    provenance = "live"

    def __init__(self, settings: Settings) -> None:
        if not settings.paid_calls_enabled:
            raise BlockedLive("paid Claude calls are not enabled (DBXAUTO_PAID_CALLS is not true)")
        import anthropic  # imported here so offline use never loads the client
        self._client = anthropic.Anthropic()
        self._sdk = anthropic

    def count_tokens(self, request: dict) -> int:
        params = {k: request[k] for k in ("model", "system", "messages", "tools") if k in request}
        return int(self._client.messages.count_tokens(**params).input_tokens)

    def create(self, request: dict) -> ModelResponse:
        # Automatic prompt caching: each agent turn resends the whole growing conversation, so caching the prefix
        # cuts input cost to about a tenth on every turn after the first. Streaming avoids HTTP timeouts.
        with self._client.messages.stream(**request, cache_control={"type": "ephemeral"}) as stream:
            msg = stream.get_final_message()
        blocks = []
        for b in msg.content:
            if b.type == "text":
                blocks.append(Block("text", text=b.text))
            elif b.type == "tool_use":
                blocks.append(Block("tool_use", id=b.id, name=b.name, input=dict(b.input or {})))
            # thinking blocks are neither stored nor shown
        u = msg.usage
        return ModelResponse(blocks, msg.stop_reason or "", u.input_tokens, u.output_tokens,
                             u.cache_read_input_tokens or 0, u.cache_creation_input_tokens or 0,
                             getattr(msg, "_request_id", None), msg.model)


def estimate_tokens(request: dict) -> int:
    """Conservative local estimate (about 3 characters per token) used when counting is unavailable."""
    return len(json.dumps({k: request.get(k) for k in ("system", "messages", "tools")}, default=str)) // 3 + 50


class ModelGateway:
    def __init__(self, manager: RunManager, transport: ModelTransport | None) -> None:
        self.m = manager
        self.s = manager.s
        self.transport = transport
        price = PRICES.get(self.s.model_id)
        self.pricing = Pricing(price["input"], price["output"], price["cache_read"], price["cache_write"]) if price else None

    # ------------------------------------------------------------------ budget
    def budget(self, run_id: str) -> ModelBudget:
        return ModelBudget(self.m.ledger, run_id, self.s.caps.model_budget_usd, self.pricing,
                           max_output_tokens=self.s.caps.max_output_tokens_per_request, min_useful_output_tokens=self.s.min_output_tokens)

    def held(self, run_id: str) -> Decimal:
        rows = self.m.ledger.all("SELECT amount FROM budget_reservations WHERE run_id = ? AND state = 'held'", (run_id,))
        return sum((Decimal(r["amount"]) for r in rows), Decimal("0"))

    def worst_case(self, input_tokens: int, output_tokens: int) -> Decimal:
        p = self.pricing
        return (Decimal(input_tokens) * p.input_per_mtok + Decimal(output_tokens) * p.output_per_mtok) / MILLION

    def protected_reserve(self, run_id: str, object_id: str | None) -> Decimal:
        """Keep enough for every other unfinished object to make one QA generation call."""
        others = [o for o in self.m.objects(run_id) if o["object_id"] != object_id and not o["is_terminal"]]
        return self.worst_case(20_000, self.s.min_output_tokens) * len(others)

    def status(self, run_id: str) -> dict:
        b = self.budget(run_id)
        return {"cap": str(b.cap), "spent": str(b.spent()), "held": str(self.held(run_id)),
                "remaining": str(b.cap - b.spent() - self.held(run_id)), "model": self.s.model_id, "price_version": PRICE_TABLE_VERSION}

    # ------------------------------------------------------------------ the call
    def call(self, *, run_id: str, role: str, object_id: str | None, system: str, messages: list[dict], tools: list[dict],
             purpose: str, manifest_id: str | None = None) -> ModelResponse:
        r = self.m.run(run_id)
        if not r["approval_json"] or r["status"] in {"created", "intake_complete", "awaiting_approval"}:
            raise RunError("no model call is made before the run is approved", "approval_required")
        if r["stop_reason"] == "cancel_requested":
            raise RunError("the run is being cancelled", "invalid_state")
        if self.transport is None:
            raise BlockedLive("no model transport is configured; paid calls need explicit authorization")
        if getattr(self.transport, "provenance", "") == "live":
            auth = (json.loads(r["approval_json"]).get("live_authorization") or {})
            if not (auth.get("authorized") and auth.get("paid_claude") and auth.get("run_id") == run_id):
                raise BlockedLive("this run's approval does not authorize paid Claude calls; approve it with the live authorization")
        if self.pricing is None:
            raise BlockedLive(f"no verified price for model {self.s.model_id}; paid calls are refused")
        request: dict[str, Any] = {"model": self.s.model_id, "system": system, "messages": messages,
                                   "max_tokens": self.s.caps.max_output_tokens_per_request,
                                   "output_config": {"effort": self.s.model_effort}}
        if tools:
            request["tools"] = [{**t, "strict": True} for t in tools]
            request["tool_choice"] = {"type": "auto"}
        try:
            input_tokens = self.transport.count_tokens(request)
        except Exception:  # noqa: BLE001 - fall back to a conservative estimate, never to zero
            input_tokens = estimate_tokens(request)
        reserve = self.protected_reserve(run_id, object_id) + self.held(run_id)
        decision = self.budget(run_id).pre_call(input_tokens, request["max_tokens"], reserve)
        if not decision.allowed:
            self.m.ledger.event(run_id, "budget_refused", object_id, {"role": role, "purpose": purpose, "worst_case": str(decision.worst_case_cost),
                                                                     "available": str(decision.available), "reason": decision.reason})
            raise BudgetExhausted(decision.reason)
        request["max_tokens"] = decision.max_output_tokens
        cur = self.m.ledger.execute("INSERT INTO budget_reservations (run_id, object_id, role, amount, state, at) VALUES (?,?,?,?,?,?)",
                                    (run_id, object_id, role, str(decision.worst_case_cost), "held", now()))
        hold_id = cur.lastrowid
        try:
            resp = self.transport.create(request)
        except Exception:
            self.m.ledger.execute("UPDATE budget_reservations SET state = 'released' WHERE id = ?", (hold_id,))
            raise
        truncated = resp.stop_reason == "max_tokens"
        cost = self.budget(run_id).record(purpose=purpose, input_tokens=resp.input_tokens, output_tokens=resp.output_tokens,
                                          cache_read=resp.cache_read_tokens, cache_write=resp.cache_write_tokens,
                                          worst_case=decision.worst_case_cost, max_output_tokens=decision.max_output_tokens)
        call_id = self.m.ledger.one("SELECT MAX(id) AS i FROM model_calls WHERE run_id = ?", (run_id,))["i"]
        self.m.ledger.execute("UPDATE model_calls SET request_id = ?, model = ?, role = ?, object_id = ?, reservation = ?, stop_reason = ?,"
                              " truncated = ?, provenance = ?, manifest_id = ?, price_version = ? WHERE id = ?",
                              (resp.request_id, resp.model or self.s.model_id, role, object_id, str(decision.worst_case_cost), resp.stop_reason,
                               int(truncated), self.transport.provenance, manifest_id, PRICE_TABLE_VERSION, call_id))
        self.m.ledger.execute("UPDATE budget_reservations SET state = 'settled', call_id = ? WHERE id = ?", (call_id, hold_id))
        self.m.ledger.event(run_id, "model_call", object_id, {"role": role, "purpose": purpose, "estimated_cost": str(cost.quantize(Decimal("0.0001"))),
                                                              "input_tokens": resp.input_tokens, "output_tokens": resp.output_tokens,
                                                              "stop_reason": resp.stop_reason, "truncated": truncated,
                                                              "max_tokens": decision.max_output_tokens},
                            provenance=self.transport.provenance)
        return resp
