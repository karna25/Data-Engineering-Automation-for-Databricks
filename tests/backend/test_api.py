from dataclasses import replace

from fastapi.testclient import TestClient

from dbxauto.api import create_app
from helpers import DEV_NOTEBOOK, QA_NOTEBOOK, flagship_upload


def client(mgr):
    return TestClient(create_app(mgr))


def test_health_reports_fake_mode(mgr):
    r = client(mgr).get("/api/health").json()
    assert r["status"] == "ok" and "fake" in r["databricks"]


def test_full_flow_over_http(mgr):
    # The step-wise harness endpoints are only served once the agent workflow is enabled.
    mgr.s = replace(mgr.s, agent_phase_enabled=True)
    c = client(mgr)
    wb, files = flagship_upload()
    up = [("workbook", ("domd.xlsx", wb, "application/octet-stream"))] + [("files", (n, d, "text/csv")) for n, d in files.items()]
    r = c.post("/api/runs", data={"instruction": "Build O01 and O02"}, files=up)
    assert r.status_code == 200, r.text
    run_id = r.json()["run_id"]
    assert r.json()["intake"]["n_objects"] == 2
    assert c.post(f"/api/runs/{run_id}/provision").status_code == 409
    assert c.post(f"/api/runs/{run_id}/approve", json={"approved_by": "tester"}).status_code == 200
    assert c.post(f"/api/runs/{run_id}/provision").status_code == 200
    assert c.post(f"/api/runs/{run_id}/ingest").json()["status"] == "succeeded"
    for kind, tpl, beh in (("development", DEV_NOTEBOOK, "dev_ok"), ("qa", QA_NOTEBOOK, "qa_ok")):
        nb = c.post(f"/api/runs/{run_id}/objects/O02/notebooks", json={"kind": kind, "source": tpl.format(behavior=beh)}).json()
        assert nb["scan"]["verdict"] == "approved"
        job = c.post(f"/api/runs/{run_id}/objects/O02/run", json={"kind": kind, "artifact_id": nb["artifact"]["artifact_id"]})
        assert job.status_code == 200, job.text
    run = c.get(f"/api/runs/{run_id}").json()
    assert {o["object_id"]: o["state"] for o in run["objects"]}["O02"] == "qa_passed"
    assert len(c.get(f"/api/runs/{run_id}/jobs").json()) == 2
    assert len(c.get(f"/api/runs/{run_id}/evidence").json()) == 1
    assert c.get(f"/api/runs/{run_id}/events").json()
    arts = c.get(f"/api/runs/{run_id}/artifacts").json()
    assert all("path" not in a for a in arts)
    r = c.post(f"/api/runs/{run_id}/objects/O02/signoff", json={"decision": "accepted"})
    assert r.status_code == 200


def test_rejects_non_xlsx_and_non_csv(mgr):
    c = client(mgr)
    r = c.post("/api/runs", data={"instruction": "x"}, files=[("workbook", ("domd.csv", b"a", "text/csv"))])
    assert r.status_code == 400
    wb, _ = flagship_upload()
    r = c.post("/api/runs", data={"instruction": "x"}, files=[("workbook", ("domd.xlsx", wb, "x")), ("files", ("run.sh", b"x", "x"))])
    assert r.status_code == 400


def test_unknown_run_is_404_or_409(mgr):
    assert client(mgr).get("/api/runs/r20990101zzzz").status_code in {404, 409}


def test_cors_is_local_only(mgr):
    c = client(mgr)
    r = c.options("/api/health", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") is None


def test_tool_catalog_endpoint(mgr):
    r = client(mgr).get("/api/tools").json()
    assert {t["name"] for t in r["tools"]} >= {"get_object_contract", "run_notebook"}
    assert "approve_run" in r["not_model_tools"]
