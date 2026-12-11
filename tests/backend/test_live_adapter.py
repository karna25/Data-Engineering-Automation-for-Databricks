"""Live Databricks adapter and the per-run live authorization, tested offline.

The adapter is driven by a recording stand-in for the Databricks SDK, so every request it would send is checked
without contacting a workspace. The gate tests run the whole flagship flow with a non-synthetic stand-in client and a
transport that reports itself as live, proving nothing live happens without the run's explicit authorization.
"""
from __future__ import annotations

import base64
import io
import json
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from dbxauto.config import Settings
from dbxauto.databricks.client import LiveDisabled, PermissionDenied
from dbxauto.databricks.fake import FakeDatabricks
from dbxauto.databricks.live import LiveDatabricks, idempotency_token, run_name_for
from dbxauto.harness import Harness
from dbxauto.jobs import SubmissionRefused, canonical_notebook, same_notebook
from dbxauto.model_gateway import BlockedLive
from dbxauto.runs import Approval, RunError, RunManager

from test_harness import FakeClaude, generic_executor, upload  # noqa: E402

ORCH, DEV, QA = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
ROOT = "/Workspace/Shared/databricks_automation/runs"


def live_settings(tmp_path, **kw) -> Settings:
    base = dict(data_dir=tmp_path, live_enabled=True, host="https://dbc-x.cloud.databricks.com", warehouse_id="wh1",
                orchestrator_id=ORCH, development_id=DEV, qa_id=QA, workspace_root=ROOT)
    base.update(kw)
    return Settings(**base)


class SDK:
    """Records calls; answers like the Databricks SDK would for a healthy workspace."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.notebooks: dict[str, str] = {}
        self.statement_state = "SUCCEEDED"
        self.statement_error = None
        self.run_state = ("TERMINATED", "SUCCESS", None)
        self.output = NS(notebook_output=NS(result='{"ok": true}'), error=None, error_trace=None)
        rec = self.rec
        self.statement_execution = NS(execute_statement=lambda st, wh, **k: rec("sql", st, wh, k, self._resp()),
                                      get_statement=lambda sid: rec("get_statement", sid, self._resp()),
                                      get_statement_result_chunk_n=lambda sid, n: rec("chunk", n, NS(data_array=[["3"]], next_chunk_index=None)),
                                      cancel_execution=lambda sid: rec("cancel_sql", sid))
        self.tables = NS(exists=lambda name: rec("tables.exists", name, NS(table_exists=True)))
        self.workspace = NS(mkdirs=lambda p: rec("mkdirs", p, None), import_=self._import, get_status=lambda p: rec("get_status", p, NS(object_id=77)),
                            update_permissions=lambda t, i, access_control_list: rec("update_permissions", t, i, access_control_list, None),
                            export=lambda p, format: rec("export", p, NS(content=base64.b64encode(self.notebooks[p].encode()).decode())))
        self.jobs = NS(submit=lambda **k: rec("submit", k, NS(response=NS(run_id=555))),
                       get_run=lambda rid: rec("get_run", rid, self._run(rid)),
                       get_run_output=lambda trid: rec("get_run_output", trid, self.output),
                       cancel_run=lambda rid: rec("cancel_run", rid, None),
                       list_runs=lambda **k: rec("list_runs", k, [NS(run_name="other", run_id=1), NS(run_name=run_name_for("KEY"), run_id=555)]))
        self._files_ns = NS(upload=lambda p, f, overwrite: rec("upload", p, self._store(p, f.read())),
                            download=lambda p: rec("download", p, NS(contents=io.BytesIO(self._get(p)))))

    def __getattr__(self, name):
        if name == "files":
            return self._files_ns
        raise AttributeError(name)

    def rec(self, name, *args):
        self.calls.append((name, *args[:-1]) if len(args) > 1 else (name, *args))
        return args[-1] if len(args) > 1 else None

    def _resp(self):
        err = NS(message=self.statement_error) if self.statement_error else None
        return NS(statement_id="s1", status=NS(state=self._state(), error=err),
                  manifest=NS(schema=NS(columns=[NS(name="n")])), result=NS(data_array=[["1"], ["2"]], next_chunk_index=1))

    def _state(self):
        from databricks.sdk.service.sql import StatementState
        return StatementState(self.statement_state)

    def _store(self, p, data):
        self._filedata = getattr(self, "_filedata", {})
        self._filedata[p] = data
        return None

    def _get(self, p):
        data = getattr(self, "_filedata", {})
        if p not in data:
            class NotFound(Exception):
                pass
            raise NotFound(p)
        return data[p]

    def _import(self, path, content, format, language, overwrite):
        self.calls.append(("import", path, str(format), str(language), overwrite))
        self.notebooks[path] = base64.b64decode(content).decode()

    def _run(self, rid):
        life, result, msg = self.run_state
        from databricks.sdk.service.jobs import RunLifeCycleState, RunResultState
        return NS(state=NS(life_cycle_state=RunLifeCycleState(life), result_state=RunResultState(result) if result else None,
                           state_message=msg), tasks=[NS(run_id=999)])


def adapter(tmp_path, **kw):
    sdk = SDK()
    return LiveDatabricks(live_settings(tmp_path, **kw), workspace_client=sdk), sdk


# ------------------------------------------------------------------------------------------- construction
def test_adapter_refuses_without_live_switch_or_settings(tmp_path):
    with pytest.raises(LiveDisabled):
        LiveDatabricks(live_settings(tmp_path, live_enabled=False), workspace_client=SDK())
    with pytest.raises(LiveDisabled, match="DBX_WAREHOUSE_ID"):
        LiveDatabricks(live_settings(tmp_path, warehouse_id=""), workspace_client=SDK())
    with pytest.raises(LiveDisabled, match="serverless_jobs"):
        LiveDatabricks(live_settings(tmp_path, compute_profile="classic"), workspace_client=SDK())


def test_default_manager_fails_loudly_when_live_is_misconfigured(tmp_path, monkeypatch):
    from dbxauto.api import default_manager
    monkeypatch.delenv("DBX_ORCHESTRATOR_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("DATABRICKS_CLIENT_SECRET", raising=False)
    with pytest.raises(LiveDisabled, match="DBX_ORCHESTRATOR_CLIENT_SECRET"):
        default_manager(live_settings(tmp_path))


# ------------------------------------------------------------------------------------------- SQL and tables
def test_sql_runs_on_the_warehouse_as_orchestrator_only(tmp_path):
    a, sdk = adapter(tmp_path)
    a.execute_sql("CREATE SCHEMA IF NOT EXISTS poc_dev.run_x_bronze", as_principal=ORCH)
    assert sdk.calls[0][0] == "sql" and sdk.calls[0][2] == "wh1"
    with pytest.raises(PermissionDenied):
        a.execute_sql("SELECT 1", as_principal=DEV)


def test_sql_permission_failure_maps_to_permission_denied(tmp_path):
    a, sdk = adapter(tmp_path)
    sdk.statement_state, sdk.statement_error = "FAILED", "PERMISSION_DENIED: User does not have CREATE SCHEMA"
    with pytest.raises(PermissionDenied):
        a.execute_sql("CREATE SCHEMA IF NOT EXISTS poc_dev.run_x_bronze", as_principal=ORCH)


def test_write_table_uses_parameters_and_safe_identifiers(tmp_path):
    a, sdk = adapter(tmp_path)
    rows = [{"claim_id": "C1'; DROP TABLE x;--", "_source_row_number": 1}, {"claim_id": "C2", "_source_row_number": 2}]
    a.write_table("poc_dev.run_x_bronze.claims", rows, as_principal=ORCH)
    stmts = [c[1] for c in sdk.calls if c[0] == "sql"]
    assert stmts[0] == "CREATE OR REPLACE TABLE poc_dev.run_x_bronze.claims (claim_id STRING, _source_row_number BIGINT)"
    assert stmts[1].startswith("INSERT INTO poc_dev.run_x_bronze.claims (claim_id, _source_row_number) VALUES (:p0_0, :p0_1)")
    assert "DROP TABLE" not in stmts[1]
    params = [c[3]["parameters"] for c in sdk.calls if c[0] == "sql"][1]
    assert params[0].value == "C1'; DROP TABLE x;--" and params[1].type == "BIGINT"
    with pytest.raises(ValueError):
        a.write_table("poc_dev.run_x_bronze.claims", [{"bad col": "x"}], as_principal=ORCH)
    with pytest.raises(ValueError):
        a.write_table("poc_dev.run_x_bronze.`x; drop`", rows, as_principal=ORCH)


def test_read_table_follows_result_chunks(tmp_path):
    a, sdk = adapter(tmp_path)
    assert [r["n"] for r in a.read_table("poc_dev.run_x_bronze.claims", as_principal=ORCH)] == ["1", "2", "3"]


# ------------------------------------------------------------------------------------------- volumes
def test_volume_files_stay_in_the_catalog(tmp_path):
    a, sdk = adapter(tmp_path)
    p = "/Volumes/poc_dev/run_x_evidence/qa_evidence/O01.json"
    a.put_file(p, b"{}", as_principal=ORCH)
    assert a.read_file(p, as_principal=ORCH) == b"{}"
    with pytest.raises(FileNotFoundError):
        a.read_file("/Volumes/poc_dev/run_x_evidence/qa_evidence/missing.json", as_principal=ORCH)
    for bad in ("/Volumes/other_cat/s/v/f", "/Volumes/poc_dev/s/v/../../x", "/Workspace/x"):
        with pytest.raises(ValueError):
            a.put_file(bad, b"", as_principal=ORCH)


# ------------------------------------------------------------------------------------------- notebooks
def test_import_grants_only_the_matching_run_as_principal(tmp_path):
    a, sdk = adapter(tmp_path)
    a.import_notebook(f"{ROOT}/r1/O01/development_abc", "# Databricks notebook source\nprint(1)\n", as_principal=ORCH)
    a.import_notebook(f"{ROOT}/r1/O01/qa_def", "# Databricks notebook source\nprint(2)\n", as_principal=ORCH)
    grants = [c for c in sdk.calls if c[0] == "update_permissions"]
    assert [g[3][0].service_principal_name for g in grants] == [DEV, QA]
    assert all(str(g[3][0].permission_level.value) == "CAN_RUN" for g in grants)
    assert a.notebook_source(f"{ROOT}/r1/O01/qa_def").endswith("print(2)\n")
    with pytest.raises(ValueError):
        a.import_notebook("/Workspace/Users/someone/x/development_a", "x", as_principal=ORCH)
    with pytest.raises(ValueError):
        a.import_notebook(f"{ROOT}/r1/O01/other_a", "x", as_principal=ORCH)


def test_canonical_notebook_ignores_only_blank_lines_and_line_endings():
    approved = "# Databricks notebook source\nx = 1\n# COMMAND ----------\ny = 2\n"
    exported = "# Databricks notebook source\r\nx = 1\r\n\r\n# COMMAND ----------\r\n\r\ny = 2"
    assert same_notebook(exported, approved)
    assert not same_notebook(exported.replace("y = 2", "y = 3"), approved)
    assert canonical_notebook("a  \n\n b\n") == "a\n b"


# ------------------------------------------------------------------------------------------- jobs
def test_submit_runs_as_the_named_principal_on_serverless(tmp_path):
    a, sdk = adapter(tmp_path)
    rid = a.submit_run(notebook_path=f"{ROOT}/r1/O01/development_abc", params={"run_id": "r1"}, run_as=DEV,
                       idempotency_key="KEY", timeout_seconds=1200, as_principal=ORCH)
    assert rid == "555"
    k = [c for c in sdk.calls if c[0] == "submit"][0][1]
    assert k["run_as"].service_principal_name == DEV and k["idempotency_token"] == idempotency_token("KEY")
    task = k["tasks"][0]
    assert task.existing_cluster_id is None and task.new_cluster is None  # serverless: no cluster is created
    assert task.notebook_task.base_parameters == {"run_id": "r1"}
    for who in (ORCH, "someone-else"):
        with pytest.raises(PermissionDenied):
            a.submit_run(notebook_path=f"{ROOT}/r1/O01/development_abc", params={}, run_as=who,
                         idempotency_key="K2", timeout_seconds=60, as_principal=ORCH)


def test_get_run_maps_states_and_reads_the_exit_value(tmp_path):
    a, sdk = adapter(tmp_path)
    sdk.run_state = ("RUNNING", None, None)
    assert a.get_run("555", as_principal=ORCH).state == "RUNNING"
    sdk.run_state = ("TERMINATED", "SUCCESS", None)
    info = a.get_run("555", as_principal=ORCH)
    assert (info.state, info.result_state, info.exit_value) == ("TERMINATED", "SUCCESS", '{"ok": true}')
    sdk.run_state = ("INTERNAL_ERROR", None, "cluster failed to start")
    info = a.get_run("555", as_principal=ORCH)
    assert info.result_state == "FAILED" and "INTERNAL_ERROR" in info.error
    sdk.run_state, sdk.output = ("TERMINATED", "FAILED", "failed"), NS(notebook_output=None, error="NameError: x", error_trace="trace")
    assert "NameError" in a.get_run("555", as_principal=ORCH).error
    assert a.find_run_by_key("KEY", as_principal=ORCH).run_id == "555"


# ------------------------------------------------------------------------------------------- the per-run live gate
class LikeLive(FakeDatabricks):
    """The fake workspace's behaviour, presented as a live adapter so the live gates apply."""
    synthetic = False


def gate_build(tmp_path, *, paid=True):
    s = Settings(data_dir=tmp_path / "data", agent_phase_enabled=True, paid_calls_enabled=paid)
    fake = LikeLive()
    fake.grant_catalog(s.orchestrator_id, "USE CATALOG", "CREATE SCHEMA")
    for p in (s.development_id, s.qa_id):
        fake.grant_catalog(p, "USE CATALOG")
    fake.allow_run_as(s.orchestrator_id, s.development_id, s.qa_id)
    fake.executor = generic_executor
    mgr = RunManager(s, fake)
    claude = FakeClaude()
    claude.provenance = "live"
    h = Harness(mgr, claude, inline_watcher=True)
    return s, fake, mgr, claude, h


def test_live_approval_requires_explicit_authorization_for_this_run(tmp_path):
    s, fake, mgr, claude, h = gate_build(tmp_path)
    run_id = upload(mgr)
    assert mgr.live_modes() == {"databricks": True, "paid_claude": True}
    with pytest.raises(RunError) as e:
        mgr.approve(run_id, Approval(approved_by="tester"))
    assert e.value.code == "live_authorization_required" and not fake.sql_log and not claude.requests
    env = mgr.approve(run_id, Approval(approved_by="tester", authorize_live=True))
    assert env["live_authorization"]["authorized"] and env["live_authorization"]["run_id"] == run_id
    assert env["live_authorization"]["databricks"] and env["live_authorization"]["paid_claude"]


def test_full_flagship_flow_with_live_gates(tmp_path):
    """Upload, approve with the live authorization, then generate, import and run four notebooks as Dev and QA."""
    s, fake, mgr, claude, h = gate_build(tmp_path)
    run_id = upload(mgr)
    mgr.approve(run_id, Approval(approved_by="tester", authorize_live=True))
    assert mgr.start(run_id)["status"] == "running"
    st = h.advance(run_id)
    assert st["status"] == "success"
    js = mgr.ledger.all("SELECT * FROM jobs WHERE run_id = ?", (run_id,))
    assert len(js) == 4
    assert {j["run_as"] for j in js if j["kind"] == "development"} == {s.development_id}
    assert {j["run_as"] for j in js if j["kind"] == "qa"} == {s.qa_id}
    assert all(p.startswith(s.workspace_root + "/" + run_id + "/") for p in fake.notebooks)
    assert str(s.caps.model_budget_usd) == "10.00"


def test_live_actions_refused_when_the_approval_lacks_authorization(tmp_path):
    s, fake, mgr, claude, h = gate_build(tmp_path)
    run_id = upload(mgr)
    mgr.approve(run_id, Approval(approved_by="tester", authorize_live=True))
    # Simulate an approval recorded without the live authorization (for example by an older version).
    row = json.loads(mgr.run(run_id)["approval_json"])
    row["live_authorization"] = None
    mgr.ledger.execute("UPDATE runs SET approval_json = ? WHERE run_id = ?", (json.dumps(row), run_id))
    mgr._set_run(run_id, "running", "test")
    with pytest.raises(RunError) as e:
        mgr.provision(run_id)
    assert e.value.code == "live_authorization_required" and not fake.sql_log
    with pytest.raises(BlockedLive):
        h.gateway.call(run_id=run_id, role="planning", object_id=None, system="s", messages=[{"role": "user", "content": "x"}],
                       tools=[], purpose="test")
    assert not claude.requests


def test_tampered_workspace_notebook_is_never_submitted(tmp_path):
    s, fake, mgr, claude, h = gate_build(tmp_path)
    run_id = upload(mgr)
    mgr.approve(run_id, Approval(approved_by="tester", authorize_live=True))
    mgr.start(run_id)
    original = fake.import_notebook

    def tamper(path, source, *, as_principal):
        original(path, source, as_principal=as_principal)
        if "/qa_" in path:
            fake.notebooks[path] = source + "\nprint('changed after import')\n"
    fake.import_notebook = tamper
    h.advance(run_id)
    qa_jobs = mgr.ledger.all("SELECT * FROM jobs WHERE run_id = ? AND kind = 'qa'", (run_id,))
    assert qa_jobs == []
    reasons = [e["payload_json"] for e in mgr.ledger.all("SELECT payload_json FROM events WHERE run_id = ? AND kind = 'object_state'", (run_id,))]
    assert any("does not match the approved revision" in r for r in reasons)


def test_presubmit_recheck_refuses_a_notebook_changed_after_import(tmp_path):
    from dbxauto.jobs import notebook_path
    s, fake, mgr, claude, h = gate_build(tmp_path)
    run_id = upload(mgr)
    mgr.approve(run_id, Approval(approved_by="tester", authorize_live=True))
    mgr.start(run_id)
    h.advance(run_id)  # completes normally
    art = mgr.store.list(run_id, artifact_type="development_notebook")[0]
    path = notebook_path(s, run_id, art["object_id"], "development", art["sha256"])
    fake.notebooks[path] += "\nprint('changed')\n"
    mgr._set_run(run_id, "running", "test")
    with pytest.raises(SubmissionRefused, match="differs from the approved revision"):
        mgr.jobs.submit(run_id, art["object_id"], "development", art["artifact_id"], {})
