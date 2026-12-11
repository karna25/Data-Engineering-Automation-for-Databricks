"""Local environment automation: .env creation and loading, config fixes, readiness, launcher port logic.

Offline only. Every test works on temporary files; the repository's own .env is never read or written.
"""
from __future__ import annotations

import importlib.util
import http.server
import json
import socket
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dbxauto import envfile
from dbxauto.api import create_app, default_manager
from dbxauto.config import Settings
from dbxauto.readiness import FAIL, PASS, UNVERIFIED, BLOCKED, WARN, run_checks, summary

REPO = Path(__file__).resolve().parents[2]
SECRET = "sk-test-not-a-real-value-123"


def load_launcher():
    spec = importlib.util.spec_from_file_location("start_poc", REPO / "scripts" / "start_poc.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def clean_env(monkeypatch):
    for k in list(__import__("os").environ):
        if k.startswith(("DBX_", "DBXAUTO_", "DATABRICKS_", "ANTHROPIC_")):
            monkeypatch.delenv(k, raising=False)
    return monkeypatch


# ------------------------------------------------------------------------------------------- .env creation and loading
def test_env_created_from_example_only_when_missing(tmp_path):
    example, env = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("DBX_CATALOG=poc_dev\n")
    assert envfile.ensure_env_file(env, example) is True
    assert env.read_text() == "DBX_CATALOG=poc_dev\n"
    env.write_text("DBX_CATALOG=mine\nANTHROPIC_API_KEY=" + SECRET + "\n")
    assert envfile.ensure_env_file(env, example) is False
    assert env.read_text() == "DBX_CATALOG=mine\nANTHROPIC_API_KEY=" + SECRET + "\n"


def test_repository_example_has_defaults_and_only_placeholder_identifiers_and_secrets():
    values = envfile.parse_env((REPO / ".env.example").read_text())
    for key in ("DBX_HOST", "DBX_ORCHESTRATOR_CLIENT_ID", "DBX_DEVELOPMENT_APP_ID", "DBX_QA_APP_ID", "DBX_WORKSPACE_ID"):
        assert envfile.is_placeholder(values[key]), key  # workspace identifiers are never committed
    assert values["DBX_WORKSPACE_ROOT"] == "/Workspace/Shared/databricks_automation/runs"
    assert values["DBXAUTO_MODEL_ID"] == "claude-opus-5-5"
    assert values["DBX_LIVE_ENABLED"] == values["DBXAUTO_PAID_CALLS"] == values["DBXAUTO_AGENT_PHASE"] == "false"
    for key in ("ANTHROPIC_API_KEY", "DBX_ORCHESTRATOR_CLIENT_SECRET"):
        assert envfile.is_placeholder(values[key]), key
    assert "DBXAUTO_MODEL" not in values


def test_gitignore_excludes_env_and_local_data():
    lines = (REPO / ".gitignore").read_text().splitlines()
    for pattern in (".env", ".env.*", "local_runs/", "*.sqlite", ".venv/"):
        assert pattern in lines
    assert "!.env.example" in lines


def test_load_overrides_shell_skips_placeholders_and_maps_sdk_names(tmp_path):
    env = tmp_path / ".env"
    env.write_text('# comment\nexport DBX_HOST="https://x.cloud.databricks.com"\nDBX_CATALOG=poc_dev  # inline\n'
                   "DBX_ORCHESTRATOR_CLIENT_ID=11111111-1111-4111-8111-111111111111\n"
                   f"DBX_ORCHESTRATOR_CLIENT_SECRET={SECRET}\nANTHROPIC_API_KEY=<set-locally>\nDBX_QA_APP_ID=\n")
    environ = {"DBX_CATALOG": "stale_from_shell", "ANTHROPIC_API_KEY": "from-shell"}
    res = envfile.load_env_file(env, environ)
    assert environ["DBX_CATALOG"] == "poc_dev" and "DBX_CATALOG" in res.overridden
    assert environ["DBX_HOST"] == environ["DATABRICKS_HOST"] == "https://x.cloud.databricks.com"
    assert environ["DATABRICKS_CLIENT_SECRET"] == SECRET
    assert environ["ANTHROPIC_API_KEY"] == "from-shell"  # placeholder in .env does not erase a real value
    assert set(res.placeholders) == {"ANTHROPIC_API_KEY", "DBX_QA_APP_ID"}
    text = "\n".join(envfile.describe(res))
    assert SECRET not in text and "from-shell" not in text and "DBX_CATALOG" in text


def test_set_env_value_fills_placeholder_and_refuses_real_values(tmp_path):
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=<set-locally>\nDBX_ORCHESTRATOR_CLIENT_SECRET=already-real\n")
    envfile.set_env_value("ANTHROPIC_API_KEY", SECRET, env)
    assert f"ANTHROPIC_API_KEY={SECRET}" in env.read_text()
    with pytest.raises(ValueError) as e:
        envfile.set_env_value("DBX_ORCHESTRATOR_CLIENT_SECRET", "other", env)
    assert "already-real" not in str(e.value)
    assert "DBX_ORCHESTRATOR_CLIENT_SECRET=already-real" in env.read_text()
    envfile.set_env_value("DBXAUTO_FRONTEND_PORT", "5174", env)
    assert env.read_text().endswith("DBXAUTO_FRONTEND_PORT=5174\n")


def test_bootstrap_creates_loads_and_warns_by_name_only(tmp_path, clean_env):
    example, env = tmp_path / ".env.example", tmp_path / ".env"
    example.write_text("DBX_LIVE_ENABLED=true\nDBX_HOST=https://x.cloud.databricks.com\nDBX_ORCHESTRATOR_CLIENT_SECRET=<s>\n")
    lines: list[str] = []
    envfile.bootstrap(echo=lines.append, env_path=env, example_path=example)
    out = "\n".join(lines)
    assert env.exists() and "Created" in out
    assert "DBX_ORCHESTRATOR_CLIENT_SECRET" in out and "refuse to run" in out


def test_bootstrap_without_env_and_without_create_is_quiet_about_values(tmp_path, clean_env):
    lines: list[str] = []
    envfile.bootstrap(create=False, echo=lines.append, env_path=tmp_path / ".env", example_path=tmp_path / "none")
    assert not (tmp_path / ".env").exists() and "built-in defaults" in lines[0]


# ------------------------------------------------------------------------------------------- config fixes
def test_workspace_root_default_and_legacy_sample_root(clean_env):
    assert Settings().workspace_root == "/Workspace/Shared/databricks_automation/runs"
    clean_env.setenv("DBX_WORKSPACE_ROOT", "/Workspace/approved_root/runs")
    assert Settings().workspace_root == "/Workspace/Shared/databricks_automation/runs"
    clean_env.setenv("DBX_WORKSPACE_ROOT", "/Workspace/<approved_root>/runs")
    assert Settings().workspace_root == "/Workspace/Shared/databricks_automation/runs"
    clean_env.setenv("DBX_WORKSPACE_ROOT", "/Workspace/Users/me/runs/")
    assert Settings().workspace_root == "/Workspace/Users/me/runs"


def test_model_id_name_and_fallback(clean_env):
    assert Settings().model_id == "claude-opus-5-5"
    clean_env.setenv("DBXAUTO_MODEL", "claude-sonnet-5-5")
    assert Settings().model_id == "claude-sonnet-5-5"
    clean_env.setenv("DBXAUTO_MODEL_ID", "claude-haiku-5-5")
    assert Settings().model_id == "claude-haiku-5-5"
    clean_env.setenv("DBXAUTO_MODEL_ID", "<confirm-at-design-review>")
    assert Settings().model_id == "claude-sonnet-5-5"


def test_caps_preserved(clean_env):
    caps = Settings().caps
    assert str(caps.model_budget_usd) == "10.00" and caps.max_output_tokens_per_request == 32000


def test_placeholders_never_become_settings(clean_env):
    clean_env.setenv("DBX_ORCHESTRATOR_CLIENT_ID", "<orchestrator-application-id>")
    clean_env.setenv("DBX_HOST", "https://<your-workspace-host>")
    s = Settings()
    assert s.orchestrator_id == "orchestrator-sp" and s.host == ""


def test_api_exposes_workspace_root_health_marker_and_readiness(tmp_path, clean_env):
    clean_env.setenv("DBX_ORCHESTRATOR_CLIENT_SECRET", SECRET)
    mgr = default_manager(Settings(data_dir=tmp_path))
    c = TestClient(create_app(mgr, harness=False, dispatch="sync"))
    assert c.get("/api/config").json()["workspace_root"] == "/Workspace/Shared/databricks_automation/runs"
    assert c.get("/api/health").json()["app"] == "databricks-automation"
    r = c.get("/api/readiness")
    assert r.status_code == 200 and SECRET not in r.text
    assert {"checks", "summary"} <= set(r.json())


# ------------------------------------------------------------------------------------------- readiness
def _example_env() -> dict:
    return envfile.parse_env((REPO / ".env.example").read_text())


# What a filled-in local .env adds to the template (fictional identifiers).
FILLED_IDENTIFIERS = {"DBX_HOST": "https://dbc-00000000-0000.cloud.databricks.com",
                      "DBX_ORCHESTRATOR_CLIENT_ID": "11111111-1111-4111-8111-111111111111",
                      "DBX_DEVELOPMENT_APP_ID": "22222222-2222-4222-8222-222222222222",
                      "DBX_QA_APP_ID": "33333333-3333-4333-8333-333333333333"}


def test_readiness_with_example_values_is_ready_offline(tmp_path, clean_env):
    env = {k: v for k, v in _example_env().items() if not envfile.is_placeholder(v)} | FILLED_IDENTIFIERS
    for k, v in env.items():
        clean_env.setenv(k, v)
    (tmp_path / ".env").write_text("x=1\n")
    checks = run_checks(env, env_path=tmp_path / ".env")
    by = {c.name: c for c in checks}
    assert not [c for c in checks if c.status == FAIL]
    assert by["separate principals"].status == PASS
    assert by["DBX_ORCHESTRATOR_CLIENT_SECRET"].status == WARN
    for name in ("approved compute", "catalog access", "service-principal permissions"):
        assert by[name].status == UNVERIFIED
    assert summary(checks).startswith("READY OFFLINE")
    assert "$" not in json.dumps([c.detail for c in checks])  # no budget figures in output


def test_readiness_flags_bad_values_and_never_prints_secrets(tmp_path, clean_env):
    env = {"DBX_HOST": "http://not-databricks.example", "DBX_ORCHESTRATOR_CLIENT_ID": "11111111-1111-4111-8111-111111111111",
           "DBX_DEVELOPMENT_APP_ID": "11111111-1111-4111-8111-111111111111", "DBX_QA_APP_ID": "nope",
           "DBX_ORCHESTRATOR_CLIENT_SECRET": SECRET, "ANTHROPIC_API_KEY": SECRET, "DBXAUTO_MODEL_ID": "claude-unknown"}
    for k, v in env.items():
        clean_env.setenv(k, v)
    checks = run_checks(env, env_path=tmp_path / ".env", live=True)
    by = {c.name: c for c in checks}
    assert by["DBX_HOST"].status == FAIL and by["DBX_QA_APP_ID"].status == FAIL and by["model ID"].status == FAIL
    assert by["catalog access"].status == BLOCKED
    assert SECRET not in json.dumps([c.__dict__ for c in checks])
    assert summary(checks).startswith("NOT READY")


def test_readiness_cli_exit_codes(clean_env, capsys, monkeypatch):
    from dbxauto import readiness
    monkeypatch.setattr(readiness, "run_checks", lambda live=False: [readiness.Check("a", "b", PASS, "ok")])
    monkeypatch.setattr(envfile, "bootstrap", lambda **k: None)
    assert readiness.main([]) == 0
    assert readiness.main(["--live"]) == 2
    monkeypatch.setattr(readiness, "run_checks", lambda live=False: [readiness.Check("a", "b", FAIL, "bad")])
    assert readiness.main(["--json"]) == 1
    assert '"FAIL"' in capsys.readouterr().out


# ------------------------------------------------------------------------------------------- launcher (portable parts)
def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Handler(http.server.BaseHTTPRequestHandler):
    body = b"{}"

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(self.body)

    def log_message(self, *a):
        pass


def _serve(body: bytes):
    handler = type("H", (_Handler,), {"body": body})
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def test_launcher_identifies_only_this_poc():
    sp = load_launcher()
    ours, p1 = _serve(json.dumps({"status": "ok", "app": "databricks-automation"}).encode())
    other, p2 = _serve(b'{"status": "ok"}')
    page, p3 = _serve(b"<html><head><title>Data Engineering Automation for Databricks</title></head></html>")
    try:
        assert sp.is_our_backend(p1) and not sp.is_our_backend(p2) and not sp.is_our_backend(p3)
        assert sp.is_our_frontend(p3) and not sp.is_our_frontend(p2)
    finally:
        for s in (ours, other, page):
            s.shutdown()


def test_launcher_leaves_unrelated_app_alone_and_moves_port(monkeypatch):
    sp = load_launcher()
    stopped: list[int] = []
    monkeypatch.setattr(sp, "stop_pid", stopped.append)
    other, port = _serve(b"not ours")
    try:
        new = sp.claim_port("backend", port, sp.is_our_backend)
        assert new != port and not stopped and not sp.port_in_use(new)
    finally:
        other.shutdown()
    free = _free_port()
    assert sp.claim_port("backend", free, sp.is_our_backend) == free


def test_launcher_restarts_its_own_process_only(monkeypatch):
    sp = load_launcher()
    ours, port = _serve(json.dumps({"app": "databricks-automation"}).encode())
    stopped: list[int] = []
    monkeypatch.setattr(sp, "listener_pids", lambda p: {4242})

    def fake_stop(pid):
        stopped.append(pid)
        ours.shutdown()
        ours.server_close()
    monkeypatch.setattr(sp, "stop_pid", fake_stop)
    assert sp.claim_port("backend", port, sp.is_our_backend) == port
    assert stopped == [4242]


def test_launcher_parses_windows_netstat():
    sp = load_launcher()
    text = """
  Proto  Local Address          Foreign Address        State           PID
  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1000
  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       5120
  TCP    127.0.0.1:18000        0.0.0.0:0              LISTENING       7777
  TCP    127.0.0.1:8000         127.0.0.1:50000        ESTABLISHED     5120
  TCP    [::1]:5173             [::]:0                 LISTENING       6200
"""
    assert sp.parse_netstat_listeners(text, 8000) == {5120}
    assert sp.parse_netstat_listeners(text, 5173) == {6200}
    assert sp.parse_netstat_listeners(text, 9999) == set()


def test_start_poc_cmd_is_windows_batch_with_quoted_paths():
    raw = (REPO / "START_POC.cmd").read_bytes()
    assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b"")
    text = raw.decode("ascii")
    assert '"%~dp0scripts\\start_poc.py"' in text and '"%PYEXE%"' in text
    assert "pause" in text and "taskkill" not in text  # process handling lives in start_poc.py, own processes only


def test_vite_proxy_follows_backend_url():
    cfg = (REPO / "app" / "frontend" / "vite.config.ts").read_text()
    assert "process.env.DBXAUTO_BACKEND_URL" in cfg and 'proxy: { "/api": backend }' in cfg
