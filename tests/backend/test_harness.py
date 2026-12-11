"""Phase 6 harness tests: scripted Claude (no paid calls) and the fake Databricks workspace (no live jobs).

Every model response here comes from `FakeClaude`, whose provenance is `mock`; every job runs in `FakeDatabricks`.
"""
from __future__ import annotations

import builtins
import io
import json
import re
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from helpers import DEV_NOTEBOOK, QA_NOTEBOOK, ROOT, _assertion, _behavior, _write_evidence, fake_for
from dbxauto import prompts
from dbxauto.config import Settings
from dbxauto.harness import Harness
from dbxauto.model_gateway import BlockedLive, Block, ModelGateway, ModelResponse, estimate_tokens
from dbxauto.runs import Approval, RunError, RunManager
from dbxauto.watcher import Watcher

FIX = ROOT / "_FIXTURES"
QA_LIKE = ("qa", "qa_repair")


# ---------------------------------------------------------------------------- test doubles
def dev_source(tag: str) -> str:
    src = DEV_NOTEBOOK.format(behavior=tag)
    if tag == "unsafe":
        src += "\n# COMMAND ----------\ntoken = dbutils.secrets.get('scope', 'key')\n"
    return src


def qa_source(tag: str) -> str:
    return QA_NOTEBOOK.format(behavior=tag)


def generic_executor(source: str, ctx) -> None:
    """Fake notebook execution keyed by the behavior tag; tables are per object."""
    tag = _behavior(source)
    table = f"{ctx.params['curated_schema']}.t_{ctx.params['object_id'].lower()}"
    if tag == "dev_crash":
        raise RuntimeError("[UNRESOLVED_COLUMN] column `billed_amt` cannot be resolved")
    if tag in {"dev_ok", "dev_fixed"}:
        variant = "fixed" if tag == "dev_fixed" else "v1"
        ctx.write_table(table, [{"k": str(i), "variant": variant} for i in range(3)])
        return
    if tag == "qa_crash":
        raise RuntimeError("[TABLE_OR_VIEW_NOT_FOUND] actual_view")
    rows = ctx.read_table(table)
    status = {"qa_ok": "pass", "qa_fail": "fail",
              "qa_strict": "pass" if rows and all(r["variant"] == "fixed" for r in rows) else "fail"}.get(tag)
    if status is None:
        raise RuntimeError(f"unknown behavior {tag}")
    _write_evidence(ctx, [_assertion("A01", status, 0, 0)])


class FakeClaude:
    """Scripted stand-in for Claude. The role comes from the system prompt's ROLE line and the object from the task.

    `script[(role, object_id)]` is a list of actions, one per invocation of that role for that object:
    a behavior tag to save, or "clarify", "truncate", "refuse", "nothing".
    """
    provenance = "mock"

    def __init__(self, plan: list[str] | None = None, script: dict | None = None) -> None:
        self.plan = plan
        self.script = defaultdict(list, {k: list(v) for k, v in (script or {}).items()})
        self.requests: list[dict] = []
        self._n = 0

    def count_tokens(self, request: dict) -> int:
        return estimate_tokens(request)

    def _next(self, role: str, oid: str) -> str:
        default = {"development": "dev_ok", "qa": "qa_ok", "development_repair": "dev_ok", "qa_repair": "qa_ok"}[role]
        q = self.script[(role, oid)]
        return q.pop(0) if q else default

    def create(self, request: dict) -> ModelResponse:
        self.requests.append(json.loads(json.dumps(request, default=str)))
        self._n += 1
        role = request["system"].split("\n", 1)[0].split(":", 1)[1].strip()
        first = request["messages"][0]["content"]
        m = re.search(r"OBJECT: (\S+)", first)
        oid = m.group(1) if m else None
        followup = len(request["messages"]) > 1
        tid = f"tu_{self._n}"

        def tool(name: str, **inp) -> ModelResponse:
            return self._resp([Block("tool_use", id=tid, name=name, input=inp)], "tool_use", request)

        if role == "planning":
            if followup:
                return self._resp([Block("text", text="Reported the scope.")], "end_turn", request)
            ids = self.plan if self.plan is not None else re.search(r"Approved objects: ([^(]+)\(", first).group(1).strip().split(", ")
            return tool("report_scope", object_ids=ids)
        if role == "reporting":
            return self._resp([Block("text", text="Summary of recorded facts (scripted).")], "end_turn", request)
        if not followup:
            action = self._next(role, oid)
            self._pending = action
            if action == "clarify":
                return tool("request_clarification", object_id=oid, question="Which date marks the claim as current?", rule_refs=[])
            if action == "truncate":
                return self._resp([Block("text", text="partial")], "max_tokens", request)
            if action == "refuse":
                return self._resp([], "refusal", request)
            if action == "nothing":
                return self._resp([Block("text", text="Done.")], "end_turn", request)
            return tool("get_object_contract", object_id=oid)
        action = self._pending
        src = dev_source(action) if role.startswith("development") else qa_source(action)
        return tool("save_notebook", object_id=oid, source=src, change_summary=f"scripted {action}")

    @staticmethod
    def _resp(content, stop, request) -> ModelResponse:
        return ModelResponse(content, stop, input_tokens=estimate_tokens(request), output_tokens=500, request_id="req_fake", model="claude-opus-5-5")

    def roles(self) -> list[str]:
        return [r["system"].split("\n", 1)[0].split(":", 1)[1].strip() for r in self.requests]


# ---------------------------------------------------------------------------- fixtures
def build(tmp_path: Path, *, plan=None, script=None, caps: dict | None = None, transport="fake", data_dir=None):
    s = Settings(data_dir=data_dir or tmp_path / "data", agent_phase_enabled=True)
    if caps:
        s = replace(s, caps=replace(s.caps, **caps))
    fake = fake_for(s)
    fake.executor = generic_executor
    mgr = RunManager(s, fake)
    claude = FakeClaude(plan, script) if transport == "fake" else None
    h = Harness(mgr, claude)
    return s, fake, mgr, claude, h


def upload(mgr: RunManager, fixture: str = "flagship") -> str:
    d = FIX / fixture
    files = {p.name: p.read_bytes() for p in d.glob("*.csv")}
    run_id, _ = mgr.create_run(instruction="build the curated objects", workbook_name="domd.xlsx",
                               workbook=(d / "domd.xlsx").read_bytes(), files=files)
    return run_id


def started(mgr: RunManager, fixture: str = "flagship", **approval) -> str:
    run_id = upload(mgr, fixture)
    mgr.approve(run_id, Approval(approved_by="tester", **approval))
    assert mgr.start(run_id)["status"] == "running"
    return run_id


def state(mgr, run_id, oid):
    return mgr.obj(run_id, oid)["state"]


def jobs(mgr, run_id, oid=None, kind=None):
    rows = mgr.ledger.all("SELECT * FROM jobs WHERE run_id = ? ORDER BY submitted_at", (run_id,))
    return [j for j in rows if (oid is None or j["object_id"] == oid) and (kind is None or j["kind"] == kind)]


def invocations(mgr, run_id, role):
    return sum(1 for e in mgr.ledger.events_since(run_id, 0) if e["kind"] == "role_started" and e["payload"]["role"] == role)


def request_text(req: dict) -> str:
    return json.dumps(req)


# ---------------------------------------------------------------------------- approval and scope
def test_no_model_call_or_claude_node_before_approval(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = upload(mgr)
    st = h.advance(run_id)
    assert claude.requests == []
    assert mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ?", (run_id,)) == []
    run_thread = [t for t in st["threads"] if t["object_id"] is None][0]
    assert run_thread["waiting_for"] == "approval" and run_thread["last_node"] == "authorize"
    with pytest.raises(RunError) as e:
        h.gateway.call(run_id=run_id, role="planning", object_id=None, system="x", messages=[{"role": "user", "content": "x"}],
                       tools=[], purpose="t")
    assert e.value.code == "approval_required"
    # Approving lets the same thread continue from authorize.
    mgr.approve(run_id, Approval(approved_by="tester"))
    mgr.start(run_id)
    assert h.advance(run_id)["status"] == "success"
    assert claude.roles()[0] == "planning"


def test_scope_change_returns_to_approval_before_any_databricks_work(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, plan=["O01"])
    run_id = started(mgr)
    st = h.advance(run_id)
    assert st["status"] == "awaiting_approval"
    assert fake.sql_log == [] and jobs(mgr, run_id) == []
    assert not mgr.ledger.one("SELECT 1 AS x FROM events WHERE run_id = ? AND kind = 'provisioned'", (run_id,))
    assert [t["waiting_for"] for t in st["threads"] if t["object_id"] is None] == ["approval"]
    # Re-approval of the interpreted one-object scope (a development slice) resumes without planning again.
    mgr.approve(run_id, Approval(approved_by="tester", allow_dev_slice=True))
    st = h.advance(run_id)
    assert state(mgr, run_id, "O01") == "qa_passed" and state(mgr, run_id, "O02") == "skipped"
    assert invocations(mgr, run_id, "planning") == 1
    assert st["status"] == "partial_success"


# ---------------------------------------------------------------------------- the happy path
def test_flagship_two_objects_end_to_end_with_mocks(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    st = h.advance(run_id)
    assert st["status"] == "success"
    assert [state(mgr, run_id, o) for o in ("O01", "O02")] == ["qa_passed", "qa_passed"]
    assert all(t["finished"] for t in st["threads"])
    js = jobs(mgr, run_id)
    assert len(js) == 4 and mgr.jobs.jobs_used(run_id) == 4
    # Three principals: generated notebooks never run as the orchestrator.
    assert {j["run_as"] for j in js if j["kind"] == "development"} == {s.development_id}
    assert {j["run_as"] for j in js if j["kind"] == "qa"} == {s.qa_id}
    assert s.orchestrator_id not in {j["run_as"] for j in js}
    # Signoff stays separate and pending.
    assert mgr.summary(run_id)["signoff_summary"] == "pending"
    rep = json.loads(mgr.store.read(mgr.store.list(run_id, artifact_type="run_report")[-1]["artifact_id"]))
    assert rep["facts"]["status"] == "success" and rep["facts"]["databricks_evidence"].startswith("MOCK")
    assert rep["facts"]["model_evidence"] == ["mock"] and rep["narrative_provenance"] == "mock"
    assert all(o["outstanding"] == "signoff" for o in rep["facts"]["objects"])


def test_event_provenance_is_truthful(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    ev = mgr.ledger.events_since(run_id, 0)
    by_kind = defaultdict(set)
    for e in ev:
        by_kind[e["kind"]].add(e["provenance"])
    assert by_kind["model_call"] == {"mock"}
    assert by_kind["tool_call"] == {"local"}
    assert by_kind["job_submitted"] == {"mock"} and by_kind["job_state"] == {"mock"}
    assert "live" not in {e["provenance"] for e in ev}


def test_alternate_fixture_and_source_counts(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    flag = upload(mgr, "flagship")
    alt = upload(mgr, "alternate")
    assert len(mgr.intake(flag)["sources"]) == 4
    assert len(mgr.intake(alt)["sources"]) == 5
    mgr.approve(alt, Approval(approved_by="tester"))
    mgr.start(alt)
    assert h.advance(alt)["status"] == "success"
    assert len(mgr.bronze_schema(alt)) == 5


# ---------------------------------------------------------------------------- QA results and human decisions
def test_real_qa_failure_is_preserved_and_never_repaired(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O02"): ["qa_fail"]})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert state(mgr, run_id, "O02") == "awaiting_human_decision" and st["status"] == "awaiting_human_decision"
    assert state(mgr, run_id, "O01") == "qa_passed"
    assert "development_repair" not in claude.roles() and "qa_repair" not in claude.roles()
    assert [t["waiting_for"] for t in st["threads"] if t["object_id"] == "O02"] == ["decision"]
    mgr.human_decision(run_id, "O02", "accept_finding", "reviewer", "real data issue")
    st = h.advance(run_id)
    assert state(mgr, run_id, "O02") == "qa_failed" and st["status"] == "partial_success"
    assert len(jobs(mgr, run_id, "O02")) == 2


def test_reject_assertion_is_recorded_and_qa_is_not_edited(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O01"): ["qa_fail"]})
    run_id = started(mgr)
    h.advance(run_id)
    mgr.human_decision(run_id, "O01", "reject_assertion", "reviewer", "assertion A01 misreads the rule")
    h.advance(run_id)
    assert state(mgr, run_id, "O01") == "qa_failed"
    assert mgr.history(run_id)["human_decisions"][-1]["decision"] == "reject_assertion"
    assert len(mgr.store.list(run_id, "O01", "qa_notebook")) == 1


def test_human_approved_development_change_reruns_the_same_sealed_qa(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O02"): ["qa_strict"], ("development_repair", "O02"): ["dev_fixed"]})
    run_id = started(mgr)
    h.advance(run_id)
    assert state(mgr, run_id, "O02") == "awaiting_human_decision"
    mgr.human_decision(run_id, "O02", "request_development_change", "reviewer", "totals must exclude voided lines")
    st = h.advance(run_id)
    assert state(mgr, run_id, "O02") == "qa_passed" and st["status"] == "success"
    qa_jobs = jobs(mgr, run_id, "O02", "qa")
    assert len(qa_jobs) == 2 and qa_jobs[0]["artifact_id"] == qa_jobs[1]["artifact_id"]  # same sealed QA revision
    assert len(mgr.store.list(run_id, "O02", "qa_notebook")) == 1
    devs = mgr.store.list(run_id, "O02", "development_notebook")
    assert len(devs) == 2 and devs[1]["parent_id"] == devs[0]["artifact_id"]
    assert mgr.obj(run_id, "O02")["dev_repairs_used"] == 1
    req = [r for r in claude.requests if r["system"].startswith("ROLE: development_repair")][0]
    text = request_text({"messages": req["messages"]})  # everything except the shared format rules in the system prompt
    assert "totals must exclude voided lines" in text and "test-behavior: qa_" not in text and "dbutils.fs.put(evidence_path" not in text
    assert mgr.store.list(run_id, "O02", "diff")


def test_clarify_contract_regenerates_qa_from_a_new_manifest(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O01"): ["qa_strict", "qa_ok"]})
    run_id = started(mgr)
    h.advance(run_id)
    mgr.human_decision(run_id, "O01", "clarify_contract", "reviewer", "A01 applies only to current claims")
    st = h.advance(run_id)
    assert state(mgr, run_id, "O01") == "qa_passed" and st["status"] == "success"
    assert len(jobs(mgr, run_id, "O01", "development")) == 1 and len(jobs(mgr, run_id, "O01", "qa")) == 2
    manifests = [json.loads(mgr.store.read(a["artifact_id"])) for a in mgr.store.list(run_id, "O01", "qa_input_manifest")]
    assert any(i["artifact_type"] == "clarification" for i in manifests[-1]["items"])


def test_request_development_change_respects_the_repair_bound(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O01"): ["qa_fail"]})
    run_id = started(mgr)
    h.advance(run_id)
    mgr.ledger.execute("UPDATE objects SET dev_repairs_used = 2 WHERE run_id = ? AND object_id = 'O01'", (run_id,))
    with pytest.raises(RunError) as e:
        mgr.human_decision(run_id, "O01", "request_development_change", "reviewer")
    assert e.value.code == "repair_bound"


# ---------------------------------------------------------------------------- repairs
def test_development_code_error_is_repaired_in_isolation(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): ["dev_crash"]})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert st["status"] == "success" and mgr.obj(run_id, "O01")["dev_repairs_used"] == 1
    req = [r for r in claude.requests if r["system"].startswith("ROLE: development_repair")][0]
    text = request_text(req)
    assert "UNRESOLVED_COLUMN" in text and "test-behavior: dev_crash" in text
    assert "test-behavior: qa_" not in text and "qa_notebook" not in text
    diff = json.loads(mgr.store.list(run_id, "O01", "diff")[0]["meta_json"])
    assert diff["kind"] == "development" and diff["lines_kept"] >= diff["lines_before"] - 1
    fails = [e for e in mgr.ledger.events_since(run_id, 0) if e["kind"] == "failure_classified"]
    assert fails[0]["payload"]["class"] == "code_exception"


def test_repair_bound_ends_in_terminal_dev_failed(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): ["dev_crash"],
                                                      ("development_repair", "O01"): ["dev_crash", "dev_crash", "dev_ok"]})
    run_id = started(mgr)
    st = h.advance(run_id)
    o = mgr.obj(run_id, "O01")
    assert o["state"] == "dev_failed" and o["is_terminal"] and o["dev_repairs_used"] == 2
    assert len(jobs(mgr, run_id, "O01", "development")) == 3 and jobs(mgr, run_id, "O01", "qa") == []
    revs = mgr.store.list(run_id, "O01", "development_notebook")
    assert [r["parent_id"] for r in revs[1:]] == [revs[0]["artifact_id"], revs[1]["artifact_id"]]  # immutable chain
    assert len(mgr.store.list(run_id, "O01", "diff")) == 2
    # Independent progress: O02 still passed, and the roll-up is partial success.
    assert state(mgr, run_id, "O02") == "qa_passed" and st["status"] == "partial_success"


def test_qa_error_is_repaired_without_development_code(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O02"): ["qa_crash"]})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert st["status"] == "success" and mgr.obj(run_id, "O02")["qa_repairs_used"] == 1
    reqs = [r for r in claude.requests if r["system"].startswith("ROLE: qa_repair")]
    text = request_text(reqs[0])
    assert "TABLE_OR_VIEW_NOT_FOUND" in text and "test-behavior: dev_" not in text and "development_notebook" not in text
    manifests = [json.loads(mgr.store.read(a["artifact_id"])) for a in mgr.store.list(run_id, "O02", "qa_input_manifest")]
    assert manifests and all(m["check_result"] == "passed" for m in manifests)
    assert {m["purpose"].split(":")[0] for m in manifests} == {"qa", "qa_repair"}
    # Every QA-role model call carries the manifest checked just before it.
    for row in mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ? AND role IN ('qa', 'qa_repair')", (run_id,)):
        assert row["manifest_id"]


def test_scan_rejection_gets_one_fix_then_is_terminal(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): ["unsafe"], ("development_repair", "O01"): ["unsafe"]})
    run_id = started(mgr)
    h.advance(run_id)
    o = mgr.obj(run_id, "O01")
    assert o["state"] == "scan_rejected" and o["is_terminal"] and o["scan_repairs_used"] == 1
    assert jobs(mgr, run_id, "O01") == []  # rejected code never ran
    verdicts = [r["verdict"] for r in mgr.ledger.all("SELECT s.verdict FROM scans s JOIN artifacts a ON a.artifact_id = s.artifact_id"
                                                     " WHERE a.run_id = ? AND a.object_id = 'O01' AND a.artifact_type = 'development_notebook'", (run_id,))]
    assert verdicts == ["rejected", "rejected"]


def test_scan_fix_then_success(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O02"): ["unsafe"]})
    run_id = started(mgr)
    assert h.advance(run_id)["status"] == "success"
    assert mgr.obj(run_id, "O02")["scan_repairs_used"] == 1


# ---------------------------------------------------------------------------- QA isolation
def test_qa_manifest_refuses_a_request_contaminated_with_development_code(tmp_path, monkeypatch):
    s, fake, mgr, claude, h = build(tmp_path)
    original = h.qa_task

    def leaky(run_id, oid):
        text, items = original(run_id, oid)
        dev = mgr.store.list(run_id, oid, "development_notebook")[-1]
        return text + "\n" + mgr.store.read(dev["artifact_id"]).decode(), items

    monkeypatch.setattr(h, "qa_task", leaky)
    run_id = started(mgr)
    h.advance(run_id)
    for oid in ("O01", "O02"):
        o = mgr.obj(run_id, oid)
        assert o["state"] == "blocked" and "qa_isolation_violation" in o["reason"]
    assert "qa" not in claude.roles()  # nothing was sent
    man = json.loads(mgr.store.read(mgr.store.list(run_id, "O01", "qa_input_manifest")[-1]["artifact_id"]))
    assert man["check_result"] == "refused" and any("Development source" in r for r in man["reasons"])


def test_qa_envelope_holds_only_allowed_artifact_types(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    for a in mgr.store.list(run_id, artifact_type="qa_input_manifest"):
        man = json.loads(mgr.store.read(a["artifact_id"]))
        assert {i["artifact_type"] for i in man["items"]} <= {"object_contract", "bronze_schema", "clarification", "qa_notebook", "repair_context"}


# ---------------------------------------------------------------------------- tools and prompts
def test_role_scoped_tools_and_no_submission_tool(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    by_role = defaultdict(set)
    for r in claude.requests:
        role = r["system"].split("\n", 1)[0].split(":", 1)[1].strip()
        by_role[role] |= {t["name"] for t in r.get("tools", [])}
        assert all(t.get("strict") is True for t in r.get("tools", []))
        assert r.get("tool_choice", {"type": "auto"}) == {"type": "auto"}
    assert all("run_notebook" not in names for names in by_role.values())
    assert "report_scope" in by_role["planning"] and "report_scope" not in by_role["development"]
    assert "get_qa_evidence" not in by_role["development"] and "get_notebook" in by_role["qa"]


def test_object_scoped_calls_cannot_touch_another_object(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    class Cross(FakeClaude):
        def create(self, request):
            self.requests.append(request)
            if len(request["messages"]) == 1:
                return self._resp([Block("tool_use", id="x", name="get_object_contract", input={"object_id": "O02"})], "tool_use", request)
            return self._resp([Block("text", text="ok")], "end_turn", request)
    h.gateway.transport = Cross()
    h.run_role(run_id, "development", "O01", "OBJECT: O01")
    result = h.gateway.transport.requests[-1]["messages"][2]["content"][0]
    assert result["is_error"] and "O01 only" in result["content"]


def test_prompts_require_source_grain_rules_and_the_contract_has_line_level_inputs(tmp_path):
    assert "source-grain" in prompts.DEVELOPMENT and "line-level" in prompts.DEVELOPMENT
    assert "line-level" in prompts.QA
    for p in prompts.ROLE_PROMPTS.values():
        assert p.startswith("ROLE: ")
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    contract, _ = mgr.object_contract(run_id, "O02")
    assert "claim_lines" in json.dumps(contract)


def test_no_eval_reads(tmp_path, monkeypatch):
    s, fake, mgr, claude, h = build(tmp_path)
    opened: list[str] = []
    real_open, real_io_open = builtins.open, io.open

    def spy(file, *a, **kw):
        opened.append(str(file))
        return real_open(file, *a, **kw)

    def spy_io(file, *a, **kw):
        opened.append(str(file))
        return real_io_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(io, "open", spy_io)
    run_id = started(mgr)
    h.advance(run_id)
    assert opened and not [p for p in opened if re.search(r"(^|[/\\])eval([/\\]|$)", p)]
    assert not any(re.search(r"(^|[/\\\"' ])eval/", request_text(r)) for r in claude.requests)


# ---------------------------------------------------------------------------- budget
def test_usage_is_accounted_at_the_configured_prices(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    rows = mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ?", (run_id,))
    assert rows and len(rows) == len(claude.requests)
    for r in rows:
        expect = (Decimal(r["input_tokens"]) * Decimal("4") + Decimal(r["output_tokens"]) * Decimal("20")) / Decimal(1_000_000)
        assert Decimal(r["estimated_cost"]) == expect
        assert Decimal(r["reservation"]) >= Decimal(r["estimated_cost"])
        assert r["model"] == "claude-opus-5-5" and r["provenance"] == "mock" and r["price_version"] and r["request_id"] == "req_fake"
    assert mgr.ledger.all("SELECT * FROM budget_reservations WHERE run_id = ? AND state = 'held'", (run_id,)) == []
    assert Decimal(h.gateway.status(run_id)["spent"]) == sum(Decimal(r["estimated_cost"]) for r in rows)


def test_worst_case_check_refuses_before_sending(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, caps={"model_budget_usd": Decimal("0.05")})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert claude.requests == []
    assert mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ?", (run_id,)) == []
    assert [e for e in mgr.ledger.events_since(run_id, 0) if e["kind"] == "budget_refused"]
    assert st["status"] == "budget_exhausted" and jobs(mgr, run_id) == []


def test_output_limit_is_lowered_to_fit_and_spend_stays_under_the_cap(tmp_path):
    cap = Decimal("0.60")
    s, fake, mgr, claude, h = build(tmp_path, caps={"model_budget_usd": cap})
    run_id = started(mgr)
    h.advance(run_id)
    rows = mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ? ORDER BY id", (run_id,))
    assert rows and rows[0]["max_output_tokens"] < s.caps.max_output_tokens_per_request and rows[0]["max_output_tokens"] >= s.min_output_tokens
    assert sum(Decimal(r["worst_case_cost"]) for r in rows[:1]) <= cap
    assert sum(Decimal(r["estimated_cost"]) for r in rows) <= cap


# ---------------------------------------------------------------------------- model stop reasons and clarification
@pytest.mark.parametrize("action,label", [("truncate", "truncated"), ("refuse", "refused"), ("nothing", "no Development notebook")])
def test_model_stops_are_never_treated_as_success(tmp_path, action, label):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): [action]})
    run_id = started(mgr)
    h.advance(run_id)
    o = mgr.obj(run_id, "O01")
    assert o["state"] == "blocked" and label in o["reason"]
    assert mgr.store.list(run_id, "O01", "development_notebook") == []


def test_clarification_pauses_one_object_and_resumes_after_the_answer(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): ["clarify", "dev_ok"]})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert state(mgr, run_id, "O01") == "awaiting_clarification" and state(mgr, run_id, "O02") == "qa_passed"
    assert st["status"] == "awaiting_clarification"
    q = mgr.store.list(run_id, "O01", "clarification")[0]
    mgr.answer_clarification(run_id, "O01", q["artifact_id"], "Use the latest service date.", "reviewer")
    assert h.advance(run_id)["status"] == "success"


# ---------------------------------------------------------------------------- jobs, watcher, cancel, restart
def test_scanned_bytes_must_equal_imported_bytes(tmp_path, monkeypatch):
    s, fake, mgr, claude, h = build(tmp_path)
    real = fake.import_notebook
    monkeypatch.setattr(fake, "import_notebook", lambda path, source, *, as_principal: real(path, source + "\n# altered", as_principal=as_principal))
    run_id = started(mgr)
    h.advance(run_id)
    o = mgr.obj(run_id, "O01")
    assert o["state"] == "blocked" and "does not match the approved revision hash" in o["reason"]
    assert jobs(mgr, run_id) == []


def test_job_cap_stops_new_submissions(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, caps={"max_notebook_jobs": 3})
    run_id = started(mgr)
    st = h.advance(run_id)
    assert mgr.jobs.jobs_used(run_id) == 3
    assert st["status"] == "budget_exhausted"
    assert any(o["state"] == "budget_exhausted" for o in mgr.objects(run_id))


def test_watcher_records_observations_only(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    fake.auto_complete = False
    run_id = started(mgr)
    st = h.advance(run_id)
    assert {state(mgr, run_id, o) for o in ("O01", "O02")} == {"dev_running"}
    assert {t["waiting_for"] for t in st["threads"] if t["object_id"]} == {"job"}
    fake.auto_complete = True
    assert Watcher(mgr).poll_once(run_id) == 2
    assert {state(mgr, run_id, o) for o in ("O01", "O02")} == {"dev_running"}  # the watcher changed no object state
    obs = mgr.ledger.all("SELECT * FROM job_observations")
    assert len(obs) == 2 and {o["observer"] for o in obs} == {"watcher"}
    assert h.advance(run_id)["status"] == "success"


def test_cancel_stops_jobs_and_model_calls(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    fake.auto_complete = False
    run_id = started(mgr)
    h.advance(run_id)
    calls_before = len(claude.requests)
    out = mgr.cancel(run_id)
    assert out["confirmed"]
    st = h.advance(run_id)
    assert st["status"] == "cancelled"
    assert {state(mgr, run_id, o) for o in ("O01", "O02")} == {"cancelled"}
    assert {j["result_state"] for j in jobs(mgr, run_id)} == {"CANCELED"}
    assert len(claude.requests) == calls_before
    assert all(t["finished"] for t in st["threads"])


def test_restart_resumes_from_checkpoints_without_duplicate_submissions(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    fake.auto_complete = False
    run_id = started(mgr)
    h.advance(run_id)
    assert len(jobs(mgr, run_id)) == 2
    h.close()
    # A new process: new manager and harness over the same ledger and checkpoint files, same workspace.
    mgr2 = RunManager(s, fake)
    h2 = Harness(mgr2, claude)
    fake.auto_complete = True
    st = h2.advance(run_id)
    assert st["status"] == "success"
    assert len(jobs(mgr2, run_id, kind="development")) == 2 and len(jobs(mgr2, run_id, kind="qa")) == 2
    assert invocations(mgr2, run_id, "planning") == 1 and invocations(mgr2, run_id, "development") == 2


def test_applying_a_job_result_twice_changes_nothing(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    j = jobs(mgr, run_id, "O01", "qa")[0]
    n = len(mgr.ledger.all("SELECT * FROM object_transitions WHERE run_id = ?", (run_id,)))
    assert mgr.apply_job_result(j) == "qa_passed"
    assert len(mgr.ledger.all("SELECT * FROM object_transitions WHERE run_id = ?", (run_id,))) == n


# ---------------------------------------------------------------------------- BLOCKED_LIVE
def test_blocked_live_without_a_model_transport(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, transport=None)
    run_id = upload(mgr)
    mgr.approve(run_id, Approval(approved_by="tester"))
    with pytest.raises(RunError) as e:
        mgr.start(run_id)
    assert e.value.code == "BLOCKED_LIVE" and mgr.run(run_id)["status"] == "approved"
    assert mgr.adapter_status()["model"]["status"] == "BLOCKED_LIVE"
    with pytest.raises(BlockedLive):
        ModelGateway(mgr, None).call(run_id=run_id, role="planning", object_id=None, system="ROLE: planning",
                                     messages=[{"role": "user", "content": "x"}], tools=[], purpose="t")
    assert fake.sql_log == []


def test_anthropic_transport_refuses_without_paid_calls(tmp_path):
    from dbxauto.model_gateway import AnthropicTransport
    with pytest.raises(BlockedLive):
        AnthropicTransport(Settings(data_dir=tmp_path))


def test_watcher_process_is_inert_without_live_access(capsys):
    from dbxauto.watcher import main
    assert main([]) == 2
    assert "BLOCKED_LIVE" in capsys.readouterr().err


# ---------------------------------------------------------------------------- API
def test_api_drives_the_agent_workflow(tmp_path):
    from fastapi.testclient import TestClient
    from dbxauto.api import create_app
    s, fake, mgr, claude, h = build(tmp_path, script={("qa", "O02"): ["qa_fail"]})
    client = TestClient(create_app(mgr, harness=h, dispatch="sync", reconcile=False))
    d = FIX / "flagship"
    files = [("workbook", ("domd.xlsx", (d / "domd.xlsx").read_bytes()))] + [("files", (p.name, p.read_bytes())) for p in d.glob("*.csv")]
    run_id = client.post("/api/runs", data={"instruction": "build"}, files=files).json()["run_id"]
    assert client.post(f"/api/runs/{run_id}/approve", json={}).status_code == 200
    assert client.post(f"/api/runs/{run_id}/start").json()["status"] == "running"
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "awaiting_human_decision"
    g = client.get(f"/api/runs/{run_id}/graph").json()
    assert [t["waiting_for"] for t in g["threads"] if t["object_id"] == "O02"] == ["decision"]
    r = client.post(f"/api/runs/{run_id}/objects/O02/decision", json={"decision": "reject_assertion", "by": "reviewer"})
    assert r.status_code == 200
    assert client.get(f"/api/runs/{run_id}").json()["status"] == "partial_success"
    assert client.get("/api/adapter-status").json()["model"]["status"] == "MOCK"
    assert any(a["artifact_type"] == "run_report" for a in client.get(f"/api/runs/{run_id}/artifacts").json())
