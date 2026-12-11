"""Phase 4 integration: the UI-facing API over the fake workspace, without Claude or the agent harness."""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dbxauto.api import create_app
from dbxauto.runs import RunManager
from helpers import ROOT, fake_for

FIX = ROOT / "_FIXTURES"


def bundle(path: Path) -> list[tuple]:
    up = [("workbook", ("domd.xlsx", (path / "domd.xlsx").read_bytes(), "application/octet-stream"))]
    return up + [("files", (p.name, p.read_bytes(), "text/csv")) for p in sorted(path.glob("*.csv"))]


def new_run(c: TestClient, path: Path = FIX / "flagship") -> dict:
    r = c.post("/api/runs", data={"instruction": "Build the objects in the DOMD"}, files=bundle(path))
    assert r.status_code == 200, r.text
    return r.json()


def started(c: TestClient, path: Path = FIX / "flagship") -> str:
    run_id = new_run(c, path)["run_id"]
    assert c.post(f"/api/runs/{run_id}/approve", json={"approved_by": "tester"}).status_code == 200
    r = c.post(f"/api/runs/{run_id}/start")
    assert r.status_code == 200, r.text
    return run_id


@pytest.fixture
def c(mgr):
    return TestClient(create_app(mgr))


def detail(r) -> dict:
    return r.json()["detail"]


# ---------------------------------------------------------------- intake, scope and approval

def test_intake_makes_no_model_call_and_reports_adapters(c, mgr):
    body = new_run(c)
    assert body["cost"] == {"model_calls": 0, "databricks": "none"}
    assert all(len(u["sha256"]) == 64 for u in body["uploads"])
    assert c.get(f"/api/runs/{body['run_id']}/model-calls").json() == []
    status = c.get("/api/adapter-status").json()
    assert status["databricks"]["status"] == "MOCK" and status["model"]["status"] == "NOT_CONFIGURED"
    assert status["agent_phase"] == "NOT_IMPLEMENTED_AGENT_PHASE"
    assert {i["status"] for i in status["databricks"]["identities"].values()} == {"UNVERIFIED"}
    assert "anthropic" not in sys.modules


@pytest.mark.parametrize("case,sources", [("flagship", 4), ("alternate", 5)])
def test_source_count_follows_the_workbook(c, case, sources):
    intake = new_run(c, FIX / case)["intake"]
    assert intake["n_objects"] == 2 and len(intake["sources"]) == sources
    assert all(s["uploaded"] and s["declared"] for s in intake["sources"])


def test_unresolved_n_needs_confirmation(c):
    run_id = new_run(c, FIX / "scope_cases" / "s03_no_object_inventory")["run_id"]
    r = c.post(f"/api/runs/{run_id}/approve", json={"approved_by": "tester"})
    assert r.status_code == 409 and detail(r)["code"] == "approval_required"
    c.post(f"/api/runs/{run_id}/confirm-objects", json={"object_ids": ["O01", "O02"]})
    r = c.post(f"/api/runs/{run_id}/approve", json={"approved_by": "tester"})
    assert r.status_code == 200 and r.json()["object_ids"] == ["O01", "O02"]


def test_one_and_three_objects_need_their_own_authorization(c):
    one = new_run(c, FIX / "scope_cases" / "s01_one_object")["run_id"]
    assert detail(c.post(f"/api/runs/{one}/approve", json={}))["code"] == "approval_required"
    assert c.post(f"/api/runs/{one}/approve", json={"allow_dev_slice": True}).status_code == 200
    three = new_run(c, FIX / "scope_cases" / "s02_three_objects")["run_id"]
    assert detail(c.post(f"/api/runs/{three}/approve", json={}))["code"] == "scope_conflict"


def test_approval_payload_is_typed_and_marks_unverified_settings(c):
    run_id = new_run(c)["run_id"]
    bad = c.post(f"/api/runs/{run_id}/approve", json={"object_ids": ["O01"]})
    assert bad.status_code == 409 and detail(bad)["code"] == "scope_conflict"
    env = c.post(f"/api/runs/{run_id}/approve", json={"object_ids": ["O02", "O01"]}).json()
    assert env["version"] == 1 and env["model_budget_usd"] == "10.00" and env["caps"]["max_notebook_jobs"] == "14"
    assert set(env["schemas"]) >= {"bronze", "curated", "evidence"} and len(env["identities"]) == 3
    assert env["verification"]["identities"] == "UNVERIFIED" and env["verification"]["caps"] == "proposed"
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "approved"


def test_changed_caps_or_expired_approval_block_start(c, mgr):
    run_id = new_run(c)["run_id"]
    c.post(f"/api/runs/{run_id}/approve", json={})
    mgr.s = replace(mgr.s, compute_profile="bigger_cluster")
    r = c.post(f"/api/runs/{run_id}/start")
    assert r.status_code == 409 and detail(r)["code"] == "approval_stale"
    assert c.get(f"/api/runs/{run_id}").json()["status"] == "awaiting_approval"
    env = c.post(f"/api/runs/{run_id}/approve", json={}).json()
    assert env["version"] == 2 and env["kind"] == "reapproval"
    row = json.loads(mgr.run(run_id)["approval_json"])
    row["expires_at"] = "2000-01-01T00:00:00+00:00"
    mgr.ledger.execute("UPDATE runs SET approval_json = ? WHERE run_id = ?", (json.dumps(row), run_id))
    r = c.post(f"/api/runs/{run_id}/start")
    assert r.status_code == 409 and detail(r)["code"] == "approval_expired"


# ---------------------------------------------------------------- the safe start path

def test_start_stops_at_awaiting_agent_phase_without_jobs(c):
    run_id = new_run(c)["run_id"]
    assert detail(c.post(f"/api/runs/{run_id}/start"))["code"] == "approval_required"
    c.post(f"/api/runs/{run_id}/approve", json={})
    out = c.post(f"/api/runs/{run_id}/start").json()
    assert out["status"] == "awaiting_agent_phase"
    assert [s["step"] for s in out["steps"]] == ["intake", "adapter_check", "provisioning", "bronze"]
    assert {s["step"]: s["status"] for s in out["steps"]}["bronze"] == "MOCK"
    assert {s["step"]: s["provenance"] for s in out["steps"]}["provisioning"] == "mock"
    run = c.get(f"/api/runs/{run_id}").json()
    assert {o["state"] for o in run["objects"]} == {"pending"}
    assert c.get(f"/api/runs/{run_id}/jobs").json() == []
    kinds = {e["kind"] for e in c.get(f"/api/runs/{run_id}/events").json()}
    assert not kinds & {"job_submitted", "notebook_scanned", "notebook_imported", "model_call", "tool_call"}
    # Starting again repeats nothing.
    assert c.post(f"/api/runs/{run_id}/start").json()["steps"] == []


def test_agent_endpoints_are_not_implemented_yet(c):
    run_id = started(c)
    r = c.post(f"/api/runs/{run_id}/objects/O01/notebooks", json={"kind": "development", "source": "print(1)"})
    assert r.status_code == 501 and detail(r)["code"] == "NOT_IMPLEMENTED_AGENT_PHASE"
    for path in ("provision", "ingest"):
        assert c.post(f"/api/runs/{run_id}/{path}").status_code == 501
    r = c.post(f"/api/runs/{run_id}/objects/O01/run", json={"kind": "development", "artifact_id": "x"})
    assert r.status_code == 501


# ---------------------------------------------------------------- clarification and scope change (labelled test events)

def test_clarification_test_event_and_answer_persist(c, mgr):
    run_id = started(c)
    r = c.post(f"/api/runs/{run_id}/test-events", json={"kind": "clarification", "object_id": "O01",
                                                        "question": "Should age use the encounter date?", "rule_refs": ["O01-R04"]})
    assert r.status_code == 200, r.text
    obj = {o["object_id"]: o for o in c.get(f"/api/runs/{run_id}").json()["objects"]}["O01"]
    assert obj["state"] == "awaiting_clarification"
    events = c.get(f"/api/runs/{run_id}/events").json()
    asked = [e for e in events if e["kind"] == "clarification_requested"][0]
    assert asked["provenance"] == "test" and asked["payload"]["question"].startswith("[TEST EVENT]")
    q = c.get(f"/api/runs/{run_id}/objects/O01/clarifications").json()[0]
    a = c.post(f"/api/runs/{run_id}/objects/O01/clarifications/{q['clarification_id']}/answer", json={"answer": "Yes, the encounter date."})
    assert a.status_code == 200 and a.json()["state"] == "contract_ready"
    again = TestClient(create_app(RunManager(mgr.s, fake_for(mgr.s))))
    hist = again.get(f"/api/runs/{run_id}/history").json()
    assert any(x.get("answer") == "Yes, the encounter date." for x in hist["clarifications"])


def test_scope_change_needs_reapproval_and_records_both(c, mgr):
    run_id = started(c)
    r = c.post(f"/api/runs/{run_id}/test-events", json={"kind": "scope_change", "object_ids": ["O01"]})
    assert r.json() == {"status": "awaiting_approval", "scope_changed": True}
    assert detail(c.post(f"/api/runs/{run_id}/start"))["code"] == "approval_required"
    assert detail(c.post(f"/api/runs/{run_id}/approve", json={}))["code"] == "approval_required"  # N = 1 needs the slice flag
    env = c.post(f"/api/runs/{run_id}/approve", json={"object_ids": ["O01"], "allow_dev_slice": True}).json()
    assert env["kind"] == "reapproval" and env["object_ids"] == ["O01"] and env["scope_change"]["approved"] == ["O01", "O02"]
    states = {o["object_id"]: o["state"] for o in c.get(f"/api/runs/{run_id}").json()["objects"]}
    assert states == {"O01": "pending", "O02": "skipped"}
    out = c.post(f"/api/runs/{run_id}/start").json()
    assert out["status"] == "awaiting_agent_phase" and "not repeated" in out["steps"][-1]["detail"]
    again = TestClient(create_app(RunManager(mgr.s, fake_for(mgr.s))))
    assert [a["version"] for a in again.get(f"/api/runs/{run_id}/history").json()["approvals"]] == [1, 2]


def test_test_events_are_refused_against_a_live_adapter(c, mgr):
    run_id = started(c)
    mgr.synthetic = False
    r = c.post(f"/api/runs/{run_id}/test-events", json={"kind": "scope_change", "object_ids": ["O01"]})
    assert r.status_code == 403 and detail(r)["code"] == "test_events_disabled"


# ---------------------------------------------------------------- events

def sse(text: str) -> list[dict]:
    out = []
    for block in text.strip().split("\n\n"):
        item: dict = {}
        for line in block.splitlines():
            if line.startswith(":"):
                continue
            k, _, v = line.partition(": ")
            item[k] = v
        out.append(item)
    return out


def test_sse_replays_in_order_and_resumes_after_last_event_id(c):
    run_id = started(c)
    c.post(f"/api/runs/{run_id}/cancel")  # terminal, so the stream drains and ends
    full = sse(c.get(f"/api/runs/{run_id}/stream").text)
    ids = [int(b["id"]) for b in full if "id" in b]
    assert ids == sorted(ids) and len(ids) == len(set(ids)) and full[-1]["event"] == "end"
    data = [json.loads(b["data"]) for b in full if b.get("event") == "run_event"]
    assert all({"seq", "run_id", "at", "kind", "provenance"} <= set(d) for d in data)
    assert all(d["at"].endswith("+00:00") for d in data)
    resumed = sse(c.get(f"/api/runs/{run_id}/stream", headers={"Last-Event-ID": str(ids[4])}).text)
    assert [int(b["id"]) for b in resumed if "id" in b] == ids[5:]
    # State in the stream matches SQLite.
    last_status = [d["payload"]["to"] for d in data if d["kind"] == "run_status"][-1]
    assert last_status == c.get(f"/api/runs/{run_id}").json()["status"] == "cancelled"


def test_events_from_two_runs_never_mix(c):
    a, b = started(c), started(c)
    assert {e["run_id"] for e in c.get(f"/api/runs/{a}/events").json()} == {a}
    art = c.get(f"/api/runs/{a}/artifacts").json()[0]["artifact_id"]
    assert c.get(f"/api/runs/{a}/artifacts/{art}").status_code == 200
    assert c.get(f"/api/runs/{b}/artifacts/{art}").status_code == 404
    assert c.get(f"/api/runs/{b}/objects/O09/contract").status_code in {404, 409}
    hist = c.get(f"/api/runs/{b}/history").json()
    assert all(t["to_status"] for t in hist["run_transitions"]) and len(hist["approvals"]) == 1


# ---------------------------------------------------------------- cancel, restart, signoff

def test_cancel_with_no_active_job_says_nothing_was_sent(c):
    run_id = started(c)
    out = c.post(f"/api/runs/{run_id}/cancel").json()
    assert out["status"] == "cancelled" and out["confirmed"] and "no cancel request was sent" in out["databricks_cancel"]
    events = c.get(f"/api/runs/{run_id}/events").json()
    # Every object is cancelled before the run reports cancelled, and nothing claims a request reached the adapter.
    assert events[-1]["kind"] == "run_status" and events[-1]["payload"]["to"] == "cancelled"
    assert [e["provenance"] for e in events if e["kind"] == "cancel_requested"] == ["local"]


def test_cancel_stays_pending_until_the_adapter_confirms(env):
    from helpers import DEV_NOTEBOOK, approved_run
    s, fake, mgr = env
    run_id = approved_run(mgr)
    fake.auto_complete = False
    art, _ = mgr.add_notebook(run_id, "O02", "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "test")
    job = mgr.run_notebook(run_id, "O02", "development", art["artifact_id"])
    real_cancel = fake.cancel_run
    fake.cancel_run = lambda *a, **k: None  # the request is sent but not yet confirmed
    c = TestClient(create_app(mgr))
    out = c.post(f"/api/runs/{run_id}/cancel").json()
    assert out["status"] == "cancellation_pending" and out["unconfirmed"] == [job["submission_id"]]
    assert "fake workspace" in out["databricks_cancel"]
    assert c.post(f"/api/runs/{run_id}/cancel/confirm").json()["status"] == "cancellation_pending"
    real_cancel(job["databricks_run_id"], as_principal=s.orchestrator_id)
    assert c.post(f"/api/runs/{run_id}/cancel/confirm").json()["status"] == "cancelled"


def test_restart_reconciles_interrupted_runs_and_lost_jobs(env):
    from helpers import DEV_NOTEBOOK, approved_run
    s, fake, mgr = env
    interrupted = approved_run(mgr, provision=False)
    mgr.ledger.execute("UPDATE runs SET status = 'running' WHERE run_id = ?", (interrupted,))
    with_job = approved_run(mgr)
    fake.auto_complete = False
    art, _ = mgr.add_notebook(with_job, "O02", "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "test")
    mgr.run_notebook(with_job, "O02", "development", art["artifact_id"])
    # A new process: the fake workspace has forgotten its jobs.
    app = create_app(RunManager(s, fake_for(s)))
    done = {r["run_id"]: r for r in app.state.reconciled}
    assert done[interrupted]["status"] == "approved"
    assert len(done[with_job]["lost_jobs"]) == 1
    o = TestClient(app).get(f"/api/runs/{with_job}").json()["objects"]
    assert {x["object_id"]: x["state"] for x in o}["O02"] == "blocked"


def test_signoff_persists_across_restart(c, mgr):
    run_id = started(c)
    c.post(f"/api/runs/{run_id}/objects/O01/signoff", json={"decision": "rejected", "notes": "not reviewed yet"})
    again = TestClient(create_app(RunManager(mgr.s, fake_for(mgr.s))))
    o = {x["object_id"]: x for x in again.get(f"/api/runs/{run_id}").json()["objects"]}["O01"]
    assert o["signoff"] == "rejected" and o["signoff_notes"] == "not reviewed yet" and o["state"] == "pending"


def test_human_decision_only_on_a_real_failure(c):
    run_id = started(c)
    r = c.post(f"/api/runs/{run_id}/objects/O01/decision", json={"decision": "accept_finding"})
    assert r.status_code == 409 and detail(r)["code"] == "invalid_state"


# ---------------------------------------------------------------- evidence

def test_evidence_separates_a_real_failure_from_a_qa_error(env):
    from helpers import DEV_NOTEBOOK, QA_NOTEBOOK, approved_run
    s, fake, mgr = env
    c = TestClient(create_app(mgr))
    out = {}
    for beh in ("qa_fail", "qa_tamper"):
        run_id = approved_run(mgr)
        art, _ = mgr.add_notebook(run_id, "O02", "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "test")
        mgr.run_notebook(run_id, "O02", "development", art["artifact_id"])
        art, _ = mgr.add_notebook(run_id, "O02", "qa", QA_NOTEBOOK.format(behavior=beh), "test")
        mgr.run_notebook(run_id, "O02", "qa", art["artifact_id"])
        out[beh] = c.get(f"/api/runs/{run_id}/evidence").json()[0]
    assert out["qa_fail"]["outcome"] == "qa_failed" and out["qa_fail"]["hash_status"] == "verified"
    assert out["qa_fail"]["assertions"][0]["status"] == "fail" and out["qa_fail"]["provenance"] == "mock"
    assert out["qa_tamper"]["outcome"] == "qa_error" and out["qa_tamper"]["hash_status"] == "mismatch"
    assert out["qa_tamper"]["assertions"] is None


# ---------------------------------------------------------------- uploads and eval/ denial

@pytest.mark.parametrize("name,code", [("eval/expected.csv", 403), ("../secrets.csv", 400), ("..\\eval\\x.csv", 403), (".hidden.csv", 400)])
def test_unsafe_upload_names_are_refused(c, name, code):
    files = bundle(FIX / "flagship")[:1] + [("files", (name, b"a,b\n1,2\n", "text/csv"))]
    assert c.post("/api/runs", data={"instruction": "x"}, files=files).status_code == code


@pytest.mark.parametrize("path", ["/api/artifacts/..%2Feval%2Fexpected", "/api/runs/x/artifacts?path=eval/expected_outcomes",
                                  "/api/runs/eval/history", "/api/artifacts/%252e%252e%252feval%252fx"])
def test_eval_paths_are_denied(c, path):
    r = c.get(path)
    assert r.status_code == 403 and detail(r)["code"] == "eval_path_denied"


def test_upload_limits(c, mgr):
    mgr.s = replace(mgr.s, max_upload_bytes_per_file=1000)
    r = c.post("/api/runs", data={"instruction": "x"}, files=bundle(FIX / "flagship"))
    assert r.status_code == 413 and detail(r)["code"] == "upload_too_large"
    mgr.s = replace(mgr.s, max_upload_bytes_per_file=25 * 1024 * 1024)
    dup = bundle(FIX / "flagship") + [("files", ("claims.csv", b"a\n1\n", "text/csv"))]
    assert detail(c.post("/api/runs", data={"instruction": "x"}, files=dup))["code"] == "invalid_upload"
    r = c.post("/api/runs", data={"instruction": ""}, files=bundle(FIX / "flagship"))
    assert r.status_code == 422 and detail(r)["code"] == "validation"


def test_run_creation_is_rate_limited(c, mgr):
    mgr.s = replace(mgr.s, max_runs_per_minute=2)
    codes = [c.post("/api/runs", data={"instruction": "x"}, files=bundle(FIX / "flagship")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ---------------------------------------------------------------- SQLite concurrency

WRITER = textwrap.dedent('''
    import sys
    sys.path.insert(0, sys.argv[1])
    from dbxauto.ledger import Ledger
    led = Ledger(sys.argv[2])
    for i in range(int(sys.argv[4])):
        led.event(sys.argv[3], "watcher_tick", payload={"i": i}, provenance="mock")
    print("ok")
''')


def test_api_and_a_second_process_write_without_lost_updates(c, mgr, tmp_path):
    run_id = started(c)
    before = len(c.get(f"/api/runs/{run_id}/events").json())
    script = tmp_path / "writer.py"
    script.write_text(WRITER)
    n = 300
    proc = subprocess.Popen([sys.executable, str(script), str(ROOT / "app" / "backend"), str(mgr.s.ledger_path), run_id, str(n)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    errors: list[str] = []

    def api_writes() -> None:
        for i in range(60):
            r = c.post(f"/api/runs/{run_id}/objects/O0{1 + i % 2}/signoff", json={"decision": "pending", "notes": str(i)})
            if r.status_code != 200:
                errors.append(r.text)

    threads = [threading.Thread(target=api_writes) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0 and out.strip() == "ok", err
    assert not errors and "locked" not in err
    events = c.get(f"/api/runs/{run_id}/events?limit=1000").json()
    assert sum(e["kind"] == "watcher_tick" for e in events) == n
    assert sum(e["kind"] == "signoff" for e in events) == 120
    assert len(events) == before + n + 120
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert mgr.ledger.one("PRAGMA journal_mode")["journal_mode"] == "wal"
