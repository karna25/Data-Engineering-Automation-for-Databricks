import pytest

from dbxauto.states import ObjView, TransitionError, check_transition, is_terminal, roll_up, signoff_summary


def v(*states, terminal=True):
    return [ObjView(f"O{i}", s, terminal) for i, s in enumerate(states)]


def test_happy_path_transitions_are_legal():
    path = ["pending", "contract_ready", "dev_generated", "qa_generated", "scanning", "dev_running", "dev_succeeded",
            "scanning", "qa_running", "qa_passed"]
    for a, b in zip(path, path[1:]):
        check_transition(a, b)


@pytest.mark.parametrize("src,dst", [("pending", "dev_running"), ("qa_passed", "repairing"), ("dev_running", "qa_passed"),
                                     ("blocked", "pending"), ("pending", "nonsense")])
def test_illegal_transitions(src, dst):
    with pytest.raises(TransitionError):
        check_transition(src, dst)


def test_stops_allowed_from_any_live_state():
    for s in ["pending", "dev_running", "qa_repairing", "awaiting_human_decision"]:
        for stop in ["blocked", "cancelled", "budget_exhausted", "skipped"]:
            check_transition(s, stop)


def test_qa_failed_may_go_to_human_decision():
    check_transition("qa_failed", "awaiting_human_decision")


def test_bounded_failure_states():
    assert not is_terminal("dev_failed", 1)
    assert is_terminal("dev_failed", 0)
    assert is_terminal("qa_passed", 2)


@pytest.mark.parametrize("objs,kw,expected", [
    (v("qa_passed", "qa_passed"), {}, "success"),
    (v("qa_passed", "qa_failed"), {}, "partial_success"),
    (v("qa_passed", "blocked"), {}, "partial_success"),
    (v("blocked", "qa_failed"), {}, "blocked"),
    (v("qa_failed", "dev_failed"), {}, "failed"),
    (v("qa_passed", "budget_exhausted"), {"cap_stopped": True}, "budget_exhausted"),
    (v("qa_passed", "qa_passed"), {"cap_stopped": True}, "success"),
    (v("qa_passed", "dev_running", terminal=False), {"cancel_requested": True}, "cancellation_pending"),
    (v("qa_passed", "cancelled"), {"cancel_requested": True, "cancel_confirmed": True}, "cancelled"),
    (v("qa_passed") + [ObjView("x", "dev_running", False)], {}, "running"),
    (v("qa_passed") + [ObjView("x", "awaiting_human_decision", False)], {}, "awaiting_human_decision"),
    (v("qa_passed") + [ObjView("x", "awaiting_clarification", False)], {}, "awaiting_clarification"),
])
def test_roll_up_order(objs, kw, expected):
    assert roll_up(objs, **kw) == expected


def test_signoff_summary():
    assert signoff_summary(["accepted", "accepted"]) == "accepted"
    assert signoff_summary(["accepted", "rejected"]) == "rejected"
    assert signoff_summary(["accepted", "pending"]) == "pending"
