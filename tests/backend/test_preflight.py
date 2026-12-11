"""Live-readiness preflight, exercised offline with fake Databricks and Anthropic clients.

The fakes record every call so the tests can prove the preflight only reads: no create, update, run or message call.
"""
from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from dbxauto import preflight as pf
from dbxauto.config import Settings

ORCH, DEV, QA = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333"
SECRET, KEY = "dose-not-a-real-oauth-secret-42", "sk-ant-not-a-real-key-42"
ROOT = "/Workspace/Shared/databricks_automation/runs"


class NotFound(Exception):
    pass


class PermissionDenied(Exception):
    pass


class AuthenticationError(Exception):
    status_code = 401


def env(**extra):
    base = {"DBX_HOST": "https://dbc-00000000-0000.cloud.databricks.com", "DBX_ORCHESTRATOR_CLIENT_ID": ORCH,
            "DBX_ORCHESTRATOR_CLIENT_SECRET": SECRET, "DBX_DEVELOPMENT_APP_ID": DEV, "DBX_QA_APP_ID": QA,
            "DBX_WORKSPACE_ID": "1234567890123456", "DBX_ACCOUNT_ID": "acct-1", "ANTHROPIC_API_KEY": KEY,
            "DBX_WAREHOUSE_ID": "wh123"}
    base.update(extra)
    return base


@pytest.fixture
def settings(monkeypatch, tmp_path):
    for k, v in env().items():
        monkeypatch.setenv(k, v)
    return Settings(data_dir=tmp_path)


class Recorder:
    def __init__(self):
        self.calls: list[str] = []

    def rec(self, name, value=None, exc=None):
        self.calls.append(name)
        if exc:
            raise exc
        return value


class FakeWorkspace:
    """A healthy workspace by default; tests break one thing at a time."""

    def __init__(self, r: Recorder, **over):
        self.r, self.o = r, over
        me = over.get("me", NS(user_name=ORCH, display_name="orchestrator", entitlements=[NS(value="workspace-access")], groups=[]))
        self.current_user = NS(me=lambda: r.rec("current_user.me", me, over.get("me_exc")))
        self.service_principals = NS(list=lambda filter: r.rec("service_principals.list", over.get("sps", {}).get(filter.split('"')[1],
                                                                [NS(active=True, display_name="sp")])))
        rules = over.get("rules", [NS(role="roles/servicePrincipal.user", principals=[f"servicePrincipals/{ORCH}"])])
        self.account_access_control_proxy = NS(get_rule_set=lambda name, etag: r.rec("rule_sets.get", NS(grant_rules=rules)))
        self.catalogs = NS(get=lambda name: r.rec("catalogs.get", NS(owner="admin"), over.get("catalog_exc")))
        grants = over.get("grants", {ORCH: ["USE_CATALOG", "CREATE_SCHEMA"], DEV: ["USE_CATALOG"], QA: ["USE_CATALOG"]})
        self.grants = NS(get_effective=lambda t, n, principal: r.rec("grants.get_effective", NS(privilege_assignments=[
            NS(principal=principal, privileges=[NS(privilege=NS(value=p)) for p in grants.get(principal, [])])])))
        self.workspace = NS(get_status=self._status, get_permissions=lambda t, i: r.rec("workspace.get_permissions", NS(access_control_list=[
            NS(service_principal_name=ORCH, user_name=None, group_name=None,
               all_permissions=[NS(permission_level=NS(value=over.get("folder_level", "CAN_MANAGE")))])] + over.get("extra_acl", [])),
            over.get("perm_exc")))
        self.warehouses = NS(
            list=lambda: r.rec("warehouses.list", [NS(enable_serverless_compute=True)]),
            get=lambda i: r.rec("warehouses.get", NS(name="poc", enable_serverless_compute=True, auto_stop_mins=over.get("auto_stop", 10)),
                                over.get("wh_exc")),
            get_permissions=lambda i: r.rec("warehouses.get_permissions", NS(access_control_list=[
                NS(service_principal_name=ORCH, user_name=None, all_permissions=[NS(permission_level=NS(value=over.get("wh_level", "CAN_USE")))])])))

    def _status(self, path):
        if self.o.get("folder_missing"):
            return self.r.rec("workspace.get_status", exc=NotFound(f"Path ({path}) doesn't exist."))
        return self.r.rec("workspace.get_status", NS(object_type=NS(value="DIRECTORY"), object_id=123))

    def get_workspace_id(self):
        return self.r.rec("get_workspace_id", self.o.get("ws_id", 1234567890123456))


class FakeClaude:
    def __init__(self, r: Recorder, exc=None, model_id="claude-opus-5-5", max_tokens=128000):
        self.r = r
        self.models = NS(retrieve=lambda mid: r.rec("models.retrieve", NS(id=model_id, display_name="Claude Opus 5.5", max_tokens=max_tokens,
                                                                         deprecated_at=None, retires_at=None), exc),
                         list=lambda limit: r.rec("models.list", [NS(id="claude-opus-5-5"), NS(id="claude-sonnet-5-5")]))
        self.messages = NS(create=lambda **k: pytest.fail("the preflight must never send a message"))


def run(settings, r, ws=None, claude=None, environ=None):
    return pf.run_preflight(environ or env(), settings=settings,
                            w_factory=lambda s, e: ws or FakeWorkspace(r), claude_factory=lambda: claude or FakeClaude(r))


def by_name(findings):
    return {f.name: f for f in findings}


READ_ONLY = {"current_user.me", "service_principals.list", "rule_sets.get", "catalogs.get", "grants.get_effective",
             "workspace.get_status", "workspace.get_permissions", "warehouses.list", "warehouses.get", "warehouses.get_permissions", "get_workspace_id", "models.retrieve", "models.list"}


def test_healthy_setup_has_no_blockers_and_only_reads(settings):
    r = Recorder()
    f = run(settings, r)
    assert not [x for x in f if x.status == pf.BLOCKER], [x for x in f if x.status == pf.BLOCKER]
    assert set(r.calls) <= READ_ONLY
    n = by_name(f)
    assert n["OAuth sign-in as orchestrator"].status == pf.PASS
    assert n["job run-as: development"].status == n["job run-as: qa"].status == pf.PASS
    assert n["run folder permission"].status == pf.PASS and n["exact model ID"].status == pf.PASS
    assert n["serverless jobs"].status == pf.UNVERIFIED  # only a billable run can prove it
    assert n["per-run budget precheck"].status == pf.PASS
    assert pf.verdict(f).startswith("READY, WITH ITEMS TO CONFIRM")


def test_no_secret_or_dollar_figure_in_output(settings, tmp_path):
    r = Recorder()
    ws = FakeWorkspace(r, me_exc=PermissionDenied(f"invalid client secret {SECRET} Bearer abcdefghijklmnop"))
    f = run(settings, r, ws=ws, claude=FakeClaude(r, exc=AuthenticationError(f"bad key {KEY}")))
    text = json.dumps([x.__dict__ for x in f])
    assert SECRET not in text and KEY not in text and "abcdefghijklmnop" not in text
    assert "$" not in text
    report = pf.save_report(f, tmp_path).read_text()
    assert SECRET not in report and KEY not in report


def test_auth_failure_stops_databricks_checks_with_fix(settings):
    r = Recorder()
    f = run(settings, r, ws=FakeWorkspace(r, me_exc=PermissionDenied("invalid_client")))
    n = by_name(f)
    assert n["OAuth sign-in as orchestrator"].status == pf.BLOCKER and "--setup-secrets" in n["OAuth sign-in as orchestrator"].fix
    assert "catalogs.get" not in r.calls


def test_wrong_identity_and_admin_orchestrator(settings):
    r = Recorder()
    me = NS(user_name="someone@example.com", display_name="x", entitlements=None, groups=[NS(display="admins")])
    n = by_name(run(settings, r, ws=FakeWorkspace(r, me=me)))
    assert n["OAuth sign-in as orchestrator"].status == pf.BLOCKER
    assert n["orchestrator least privilege"].status == pf.WARN


def test_workspace_id_mismatch(settings):
    r = Recorder()
    n = by_name(run(settings, r, ws=FakeWorkspace(r, ws_id=111)))
    assert n["workspace ID"].status == pf.BLOCKER and "DBX_WORKSPACE_ID" in n["workspace ID"].fix


def test_missing_run_as_principal_and_role(settings):
    r = Recorder()
    ws = FakeWorkspace(r, sps={QA: []}, rules=[])
    n = by_name(run(settings, r, ws=ws))
    assert n["qa principal in workspace"].status == pf.BLOCKER
    assert n["job run-as: development"].status == pf.BLOCKER and "Service principal: User" in n["job run-as: development"].fix


def test_run_as_unverified_without_account_id(settings):
    r = Recorder()
    n = by_name(run(settings, r, environ=env(DBX_ACCOUNT_ID="<databricks-account-id>")))
    assert n["job run-as: qa"].status == pf.UNVERIFIED and "DBX_ACCOUNT_ID" in n["job run-as: qa"].fix
    assert "rule_sets.get" not in r.calls


def test_catalog_missing_gives_grant_statement(settings):
    r = Recorder()
    n = by_name(run(settings, r, ws=FakeWorkspace(r, catalog_exc=NotFound("CATALOG_DOES_NOT_EXIST"))))
    assert n["catalog poc_dev"].status == pf.BLOCKER
    assert f"GRANT USE CATALOG, CREATE SCHEMA ON CATALOG poc_dev TO `{ORCH}`" in n["catalog poc_dev"].fix


def test_missing_grants_and_too_broad_qa(settings):
    r = Recorder()
    ws = FakeWorkspace(r, grants={ORCH: ["USE_CATALOG"], DEV: ["USE_CATALOG"], QA: ["USE_CATALOG", "MODIFY"]})
    n = by_name(run(settings, r, ws=ws))
    assert n["grants on poc_dev: orchestrator"].status == pf.BLOCKER
    assert "GRANT CREATE SCHEMA ON CATALOG poc_dev" in n["grants on poc_dev: orchestrator"].fix
    assert n["containment: qa"].status == pf.BLOCKER and "REVOKE MODIFY" in n["containment: qa"].fix


def test_folder_missing_is_reported_not_created(settings):
    r = Recorder()
    n = by_name(run(settings, r, ws=FakeWorkspace(r, folder_missing=True)))
    assert n["run folder"].status == pf.BLOCKER and ROOT in n["run folder"].fix and "never creates" in n["run folder"].fix
    assert set(r.calls) <= READ_ONLY


def test_folder_without_manage(settings):
    r = Recorder()
    n = by_name(run(settings, r, ws=FakeWorkspace(r, folder_level="CAN_READ")))
    assert n["run folder permission"].status == pf.BLOCKER
    r2 = Recorder()
    n2 = by_name(run(settings, r2, ws=FakeWorkspace(r2, perm_exc=PermissionDenied("no"))))
    assert n2["run folder permission"].status == pf.BLOCKER


def test_claude_model_not_found_suggests_ids(settings):
    r = Recorder()
    n = by_name(run(settings, r, claude=FakeClaude(r, exc=NotFound("model: claude-opus-5-5"))))
    assert n["exact model ID"].status == pf.BLOCKER and "claude-opus-5-5" in n["exact model ID"].fix


def test_claude_auth_and_output_cap(settings):
    r = Recorder()
    n = by_name(run(settings, r, claude=FakeClaude(r, exc=AuthenticationError("401"))))
    assert n["API authentication"].status == pf.BLOCKER and "ant auth login" in n["API authentication"].fix
    r2 = Recorder()
    n2 = by_name(run(settings, r2, claude=FakeClaude(r2, max_tokens=8000)))
    assert n2["output token cap"].status == pf.BLOCKER


def test_missing_settings_block_without_contacting(settings):
    r = Recorder()
    f = pf.run_preflight(env(DBX_ORCHESTRATOR_CLIENT_SECRET="<orchestrator-oauth-secret>"), settings=settings, claude=False,
                         w_factory=lambda s, e: pytest.fail("must not connect"))
    assert by_name(f)["settings"].status == pf.BLOCKER and "DBX_ORCHESTRATOR_CLIENT_SECRET" in by_name(f)["settings"].detail


def test_budget_precheck_uses_configured_caps(settings):
    f = by_name(pf.check_budget(settings))
    assert f["per-run budget precheck"].status == pf.PASS and "$" not in f["per-run budget precheck"].detail
    assert str(settings.caps.model_budget_usd) == "10.00" and settings.caps.max_output_tokens_per_request == 32000


def test_cli_skips_everything_live_and_exits_cleanly(settings, monkeypatch, capsys):
    monkeypatch.setattr("dbxauto.envfile.bootstrap", lambda **k: None)
    monkeypatch.setenv("DBXAUTO_DATA_DIR", str(settings.data_dir))
    rc = pf.main(["--skip-databricks", "--skip-claude", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["findings"][0]["area"] == "budget"


def test_launcher_has_preflight_flag():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "scripts" / "start_poc.py").read_text()
    assert '"--preflight"' in src and "dbxauto.preflight" in src


def test_warehouse_required_and_checked(settings, monkeypatch):
    r = Recorder()
    n = by_name(run(settings, r))
    assert n["SQL warehouse"].status == pf.PASS and n["SQL warehouse access"].status == pf.PASS
    r2 = Recorder()
    n2 = by_name(run(settings, r2, ws=FakeWorkspace(r2, wh_level="CAN_MONITOR", auto_stop=0)))
    assert n2["SQL warehouse access"].status == pf.BLOCKER and n2["SQL warehouse"].status == pf.WARN
    monkeypatch.delenv("DBX_WAREHOUSE_ID")
    r3 = Recorder()
    n3 = by_name(run(Settings(data_dir=settings.data_dir), r3))
    assert n3["SQL warehouse"].status == pf.BLOCKER and "DBX_WAREHOUSE_ID" in n3["SQL warehouse"].fix


def test_shared_folder_exposure_is_a_warning_with_mitigation(settings):
    r = Recorder()
    users = NS(group_name="users", service_principal_name=None, user_name=None, all_permissions=[NS(permission_level=NS(value="CAN_MANAGE"))])
    n = by_name(run(settings, r, ws=FakeWorkspace(r, extra_acl=[users])))
    assert n["run folder exposure"].status == pf.WARN and "hash is checked again" in n["run folder exposure"].fix
    assert n["run folder permission"].status == pf.PASS


def test_manager_role_alone_does_not_pass_run_as():
    # Databricks refused a job run-as when the orchestrator held only servicePrincipal.manager.
    from dbxauto.preflight import RUN_AS_ROLES
    assert RUN_AS_ROLES == {"roles/servicePrincipal.user"}
