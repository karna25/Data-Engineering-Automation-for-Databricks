"""Object state machine, run-status roll-up and signoff summary."""
from __future__ import annotations

from dataclasses import dataclass

OBJECT_STATES = [
    "pending", "contract_ready", "awaiting_clarification", "dev_generated", "qa_generated", "scanning",
    "scan_rejected", "dev_running", "dev_failed", "repairing", "dev_succeeded", "qa_running", "qa_error",
    "qa_repairing", "qa_passed", "qa_failed", "awaiting_human_decision", "blocked", "skipped", "cancelled",
    "budget_exhausted",
]
RUN_NON_TERMINAL = ["created", "intake_complete", "awaiting_approval", "approved", "running", "awaiting_agent_phase",
                    "awaiting_clarification", "awaiting_human_decision", "cancellation_pending"]
# Statuses set by explicit steps rather than by the object roll-up.
RUN_HELD = {"created", "intake_complete", "awaiting_approval", "approved", "awaiting_agent_phase"}
RUN_TERMINAL = ["success", "partial_success", "failed", "blocked", "cancelled", "budget_exhausted"]

# Stops that can interrupt any non-terminal object.
_STOPS = {"blocked", "skipped", "cancelled", "budget_exhausted"}

ALLOWED: dict[str, set[str]] = {
    "pending": {"contract_ready", "awaiting_clarification"},
    "awaiting_clarification": {"contract_ready"},
    "contract_ready": {"awaiting_clarification", "dev_generated", "qa_generated"},
    "dev_generated": {"qa_generated", "scanning"},
    "qa_generated": {"dev_generated", "scanning"},
    "scanning": {"scan_rejected", "dev_running", "qa_running", "dev_succeeded"},
    "scan_rejected": {"repairing", "qa_repairing"},
    "dev_running": {"dev_failed", "dev_succeeded"},
    "dev_failed": {"repairing"},
    "repairing": {"scanning", "dev_failed"},
    "dev_succeeded": {"qa_running", "scanning"},
    "qa_running": {"qa_passed", "qa_failed", "qa_error"},
    "qa_error": {"qa_repairing"},
    "qa_repairing": {"scanning", "qa_error"},
    "qa_failed": {"awaiting_human_decision"},
    # A human decision may approve a Development change (repairing) or a contract clarification
    # (contract_ready, regenerating QA from a new manifest), or accept the finding (qa_failed).
    "awaiting_human_decision": {"repairing", "contract_ready", "qa_failed"},
    "qa_passed": set(), "blocked": set(), "skipped": set(), "cancelled": set(), "budget_exhausted": set(),
}

ALWAYS_TERMINAL = {"qa_passed", "qa_failed", "blocked", "skipped", "cancelled", "budget_exhausted"}
TERMINAL_WHEN_BOUND_USED = {"dev_failed", "qa_error", "scan_rejected"}
# Provisional (decision D-16): an object waiting on a human decision cannot progress automatically.
WAITING = {"awaiting_clarification", "awaiting_human_decision"}


class TransitionError(ValueError):
    pass


def check_transition(src: str, dst: str) -> None:
    if dst not in OBJECT_STATES:
        raise TransitionError(f"unknown state {dst}")
    if src in ALWAYS_TERMINAL and not (src == "qa_failed" and dst == "awaiting_human_decision"):
        raise TransitionError(f"{src} is terminal")
    if dst in _STOPS or dst in ALLOWED.get(src, set()):
        return
    raise TransitionError(f"illegal transition {src} -> {dst}")


def is_terminal(state: str, repair_rounds_left: int) -> bool:
    if state in ALWAYS_TERMINAL:
        return True
    return state in TERMINAL_WHEN_BOUND_USED and repair_rounds_left <= 0


@dataclass
class ObjView:
    object_id: str
    state: str
    terminal: bool
    block_reason: str | None = None


def roll_up(objects: list[ObjView], *, cancel_requested: bool = False, cancel_confirmed: bool = False,
            cap_stopped: bool = False) -> str:
    """Ordered roll-up from the spec. Returns a non-terminal waiting state while progress is still possible."""
    if cancel_requested:
        return "cancelled" if cancel_confirmed else "cancellation_pending"
    if any(not o.terminal and o.state not in WAITING for o in objects):
        return "running"
    if cap_stopped and not all(o.state in {"qa_passed", "qa_failed"} for o in objects):
        return "budget_exhausted"
    if any(o.state == "awaiting_clarification" for o in objects):
        return "awaiting_clarification"
    if any(o.state == "awaiting_human_decision" for o in objects):
        return "awaiting_human_decision"
    passed = [o for o in objects if o.state == "qa_passed"]
    if objects and len(passed) == len(objects):
        return "success"
    if passed:
        return "partial_success"
    if any(o.state == "blocked" for o in objects):
        return "blocked"
    return "failed"


def signoff_summary(values: list[str]) -> str:
    if values and all(v == "accepted" for v in values):
        return "accepted"
    if any(v == "rejected" for v in values):
        return "rejected"
    return "pending"
