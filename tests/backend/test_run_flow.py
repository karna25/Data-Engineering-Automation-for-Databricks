"""End-to-end business flow against the fake workspace (synthetic; no Databricks calls)."""
import pytest

from dbxauto.databricks.client import PermissionDenied
from dbxauto.ids import run_schemas
from dbxauto.ingestion import IngestionCapReached
from dbxauto.jobs import CapReached, SubmissionRefused
from dbxauto.runs import Approval, RunError
from helpers import DEV_NOTEBOOK, QA_NOTEBOOK, approved_run, flagship_upload

OID = "O02"


def dev(mgr, run_id, behavior="dev_ok", oid=OID):
    art, scan = mgr.add_notebook(run_id, oid, "development", DEV_NOTEBOOK.format(behavior=behavior), "test")
    assert scan.approved, scan.findings
    return mgr.run_notebook(run_id, oid, "development", art["artifact_id"])


def qa(mgr, run_id, behavior="qa_ok", oid=OID):
    art, scan = mgr.add_notebook(run_id, oid, "qa", QA_NOTEBOOK.format(behavior=behavior), "test")
    assert scan.approved, scan.findings
    return mgr.run_notebook(run_id, oid, "qa", art["artifact_id"])


def state(mgr, run_id, oid=OID):
    return mgr.obj(run_id, oid)["state"]


# ---------------------------------------------------------------- approval gate
def test_nothing_touches_databricks_before_approval(env):
    _, fake, mgr = env
    wb, files = flagship_upload()
    run_id, rep = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=wb, files=files)
    assert rep.n_objects == 2 and mgr.run(run_id)["status"] == "intake_complete"
    with pytest.raises(RunError):
        mgr.provision(run_id)
    with pytest.raises(RunError):
        mgr.ingest(run_id)
    assert fake.sql_log == [] and fake.schemas == {} and fake.tables == {}


def test_approval_records_envelope_and_objects(mgr):
    wb, files = flagship_upload()
    run_id, _ = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=wb, files=files)
    env = mgr.approve(run_id, Approval(approved_by="tester"))
    assert env["object_ids"] == ["O01", "O02"] and env["caps"]["max_notebook_jobs"] == "14"
    assert env["identities"]["development"] != env["identities"]["orchestrator"]
    assert [o["state"] for o in mgr.objects(run_id)] == ["pending", "pending"]
    with pytest.raises(RunError):
        mgr.approve(run_id, Approval(approved_by="tester"))


def test_caps_must_be_acknowledged(mgr):
    wb, files = flagship_upload()
    run_id, _ = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=wb, files=files)
    with pytest.raises(RunError):
        mgr.approve(run_id, Approval(approved_by="t", acknowledge_caps=False))


def test_single_object_needs_dev_slice_approval(mgr):
    wb, files = flagship_upload()
    run_id, _ = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=wb, files=files)
    mgr.confirm_objects(run_id, ["O02"], "tester")
    with pytest.raises(RunError):
        mgr.approve(run_id, Approval(approved_by="t"))
    assert mgr.approve(run_id, Approval(approved_by="t", allow_dev_slice=True))["object_ids"] == ["O02"]


def test_scope_change_returns_to_approval(mgr):
    run_id = approved_run(mgr, provision=False)
    assert mgr.reconcile_scope(run_id, ["O01", "O02"])
    assert not mgr.reconcile_scope(run_id, ["O01", "O02", "O03"])
    assert mgr.run(run_id)["status"] == "awaiting_approval"


# ---------------------------------------------------------------- sandbox
def test_provisioning_matches_grant_matrix(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    sch = run_schemas(s.catalog, run_id)
    assert fake.grants_on(sch["bronze"])[s.development_id] >= {"USE SCHEMA", "SELECT"}
    assert "MODIFY" not in fake.grants_on(sch["bronze"]).get(s.development_id, set())
    assert {"CREATE TABLE", "MODIFY"} <= fake.grants_on(sch["curated"])[s.development_id]
    assert "MODIFY" not in fake.grants_on(sch["curated"]).get(s.qa_id, set())
    assert s.development_id not in fake.grants_on(sch["evidence_volume"])
    assert {"WRITE VOLUME"} <= fake.grants_on(sch["evidence_volume"])[s.qa_id]


def test_bronze_is_raw_strings_with_audit_columns(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    rows = fake.tables[f"{run_schemas(s.catalog, run_id)['bronze']}.claims"]
    assert rows and all(isinstance(v, (str, int)) for v in rows[0].values())
    assert {"_ingest_run_id", "_ingested_at", "_source_file", "_file_sha256", "_source_row_number"} <= set(rows[0])
    assert rows[0]["_source_row_number"] == 1 and rows[0]["_ingest_run_id"] == run_id


def test_reingest_replaces_and_respects_cap(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    table = f"{run_schemas(s.catalog, run_id)['bronze']}.claims"
    n = len(fake.tables[table])
    dev(mgr, run_id)
    assert mgr.ingest(run_id).status == "succeeded"
    assert len(fake.tables[table]) == n
    assert mgr.obj(run_id, OID)["stale"] == 1
    with pytest.raises(IngestionCapReached):
        mgr.ingest(run_id)
    assert mgr.run(run_id)["status"] == "budget_exhausted"


def test_runs_are_isolated(env):
    s, fake, mgr = env
    a, b = approved_run(mgr), approved_run(mgr)
    assert a != b
    dev(mgr, a)
    assert not fake.table_exists(f"{run_schemas(s.catalog, b)['curated']}.curated_claim_reconciliation")
    assert fake.table_exists(f"{run_schemas(s.catalog, a)['curated']}.curated_claim_reconciliation")


# ---------------------------------------------------------------- development + QA
def test_happy_path_to_success_and_signoff(mgr):
    run_id = approved_run(mgr)
    for oid in ("O01", "O02"):
        assert dev(mgr, run_id, oid=oid)["result_state"] == "SUCCESS"
        assert state(mgr, run_id, oid) == "dev_succeeded"
        qa(mgr, run_id, oid=oid)
        assert state(mgr, run_id, oid) == "qa_passed"
    assert mgr.run(run_id)["status"] == "success"
    ev = mgr.ledger.all("SELECT * FROM qa_evidence WHERE run_id = ?", (run_id,))
    assert len(ev) == 2 and all(e["claimed_sha256"] == e["actual_sha256"] for e in ev)
    mgr.signoff(run_id, "O01", "accepted", "reviewer")
    assert mgr.summary(run_id)["signoff_summary"] == "pending"
    summary = mgr.signoff(run_id, "O02", "accepted", "reviewer")
    assert summary["signoff_summary"] == "accepted" and summary["status"] == "success"


def test_jobs_run_as_the_right_identity(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    dev(mgr, run_id)
    qa(mgr, run_id)
    jobs = mgr.ledger.all("SELECT kind, run_as FROM jobs WHERE run_id = ?", (run_id,))
    assert {(j["kind"], j["run_as"]) for j in jobs} == {("development", s.development_id), ("qa", s.qa_id)}
    assert all(j["run_as"] != s.orchestrator_id for j in jobs)


def test_qa_before_dev_is_refused(mgr):
    run_id = approved_run(mgr)
    art, _ = mgr.add_notebook(run_id, OID, "qa", QA_NOTEBOOK.format(behavior="qa_ok"), "test")
    with pytest.raises(SubmissionRefused):
        mgr.run_notebook(run_id, OID, "qa", art["artifact_id"])


def test_rejected_notebook_cannot_run(mgr):
    run_id = approved_run(mgr)
    art, scan = mgr.add_notebook(run_id, OID, "development", DEV_NOTEBOOK.format(behavior="dev_ok") + "\nimport os\n", "test")
    assert not scan.approved and state(mgr, run_id) == "scan_rejected"
    with pytest.raises(SubmissionRefused):
        mgr.run_notebook(run_id, OID, "development", art["artifact_id"])
    assert mgr.jobs.jobs_used(run_id) == 0


def test_dev_failure_then_bounded_repair(mgr):
    run_id = approved_run(mgr)
    job = dev(mgr, run_id, "dev_crash")
    assert job["failure_class"] == "code_exception" and state(mgr, run_id) == "dev_failed"
    assert not mgr.obj(run_id, OID)["is_terminal"]
    for _ in range(2):
        mgr.use_repair_round(run_id, OID, "development")
        dev(mgr, run_id, "dev_crash")
    o = mgr.obj(run_id, OID)
    assert o["state"] == "dev_failed" and o["is_terminal"] and o["dev_repairs_used"] == 2
    with pytest.raises(RunError):
        mgr.use_repair_round(run_id, OID, "development")


def test_repair_then_success(mgr):
    run_id = approved_run(mgr)
    dev(mgr, run_id, "dev_crash")
    mgr.use_repair_round(run_id, OID, "development")
    dev(mgr, run_id, "dev_ok")
    assert state(mgr, run_id) == "dev_succeeded"


def test_qa_real_failure(mgr):
    run_id = approved_run(mgr)
    dev(mgr, run_id)
    qa(mgr, run_id, "qa_fail")
    # A real failure goes straight to a person; the run never rolls up to a terminal status in between.
    assert state(mgr, run_id) == "awaiting_human_decision"
    statuses = [t["to_status"] for t in mgr.ledger.all("SELECT to_status FROM run_transitions WHERE run_id = ?", (run_id,))]
    assert "partial_success" not in statuses and "failed" not in statuses
    mgr.human_decision(run_id, OID, "accept_finding", "tester", "real data issue")
    assert state(mgr, run_id) == "qa_failed"
    assert mgr.history(run_id)["human_decisions"][0]["decision"] == "accept_finding"


@pytest.mark.parametrize("behavior,reason", [("qa_tamper", "hash"), ("qa_missing_file", "missing"), ("qa_crash", "code_exception")])
def test_untrustworthy_qa_is_an_error_not_a_pass(mgr, behavior, reason):
    run_id = approved_run(mgr)
    dev(mgr, run_id)
    qa(mgr, run_id, behavior)
    o = mgr.obj(run_id, OID)
    assert o["state"] == "qa_error" and reason in o["reason"]


def test_qa_writing_curated_is_blocked_by_permissions(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    dev(mgr, run_id)
    table = f"{run_schemas(s.catalog, run_id)['curated']}.curated_claim_reconciliation"
    before = list(fake.tables[table])
    qa(mgr, run_id, "qa_write_curated")
    assert state(mgr, run_id) == "blocked"
    assert fake.tables[table] == before


def test_dev_cannot_write_bronze(env):
    s, fake, mgr = env
    run_id = approved_run(mgr)
    table = f"{run_schemas(s.catalog, run_id)['bronze']}.claims"
    before = list(fake.tables[table])
    dev(mgr, run_id, "dev_write_bronze")
    assert state(mgr, run_id) == "blocked" and fake.tables[table] == before


def test_missing_run_as_permission_blocks(env):
    s, fake, mgr = env
    fake.run_as_allowed[s.orchestrator_id].discard(s.development_id)
    run_id = approved_run(mgr)
    art, _ = mgr.add_notebook(run_id, OID, "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "t")
    with pytest.raises(PermissionDenied):
        mgr.run_notebook(run_id, OID, "development", art["artifact_id"])
    assert state(mgr, run_id) == "blocked"


def test_orchestrator_identity_never_runs_generated_code(tmp_path):
    from dataclasses import replace

    from dbxauto.runs import RunManager
    from helpers import fake_for, settings
    s = settings(tmp_path)
    s = replace(s, development_id=s.orchestrator_id)
    mgr = RunManager(s, fake_for(s))
    run_id = approved_run(mgr)
    art, _ = mgr.add_notebook(run_id, OID, "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "t")
    with pytest.raises(SubmissionRefused):
        mgr.run_notebook(run_id, OID, "development", art["artifact_id"])


# ---------------------------------------------------------------- caps, cancel, reconcile
def test_job_cap_stops_the_run(tmp_path):
    from dataclasses import replace

    from dbxauto.runs import RunManager
    from helpers import fake_for, settings
    s = settings(tmp_path)
    s = replace(s, caps=replace(s.caps, max_notebook_jobs=2))
    mgr = RunManager(s, fake_for(s))
    run_id = approved_run(mgr)
    dev(mgr, run_id, oid="O01")
    dev(mgr, run_id, oid="O02")
    with pytest.raises(CapReached):
        qa(mgr, run_id)
    assert mgr.run(run_id)["status"] == "budget_exhausted"
    assert {o["state"] for o in mgr.objects(run_id)} == {"budget_exhausted"}


def test_cancel_waits_for_confirmation(env):
    _, fake, mgr = env
    fake.auto_complete = False
    run_id = approved_run(mgr)
    job = dev(mgr, run_id)
    assert job["state"] == "PENDING"
    out = mgr.cancel(run_id)
    assert out["status"] == "cancelled" and out["unconfirmed"] == []
    assert {o["state"] for o in mgr.objects(run_id)} == {"cancelled"}
    with pytest.raises(RunError):
        mgr.cancel(run_id)


def test_reconcile_attaches_lost_submission_instead_of_resubmitting(env):
    _, fake, mgr = env
    fake.auto_complete = False
    run_id = approved_run(mgr)
    job = dev(mgr, run_id)
    mgr.ledger.execute("UPDATE jobs SET databricks_run_id = NULL, state = 'SUBMITTING' WHERE submission_id = ?", (job["submission_id"],))
    n_runs = len(fake.runs)
    assert mgr.jobs.reconcile(run_id) == [job["submission_id"]]
    assert len(fake.runs) == n_runs
    assert mgr.ledger.one("SELECT databricks_run_id FROM jobs WHERE submission_id = ?", (job["submission_id"],))["databricks_run_id"] == job["databricks_run_id"]


def test_events_carry_provenance(mgr):
    run_id = approved_run(mgr)
    events = mgr.ledger.events_since(run_id, 0)
    by_kind = {e["kind"]: e["provenance"] for e in events}
    # Work done by the fake workspace is mock; deterministic local steps are local. Nothing claims to be live.
    assert by_kind["provisioned"] == "mock" and by_kind["ingestion"] == "mock"
    assert by_kind["run_created"] == "local" and by_kind["approved"] == "local"
    assert all(e["provenance"] in {"local", "mock"} for e in events)
    assert all(e["synthetic"] for e in events if e["provenance"] == "mock")


def test_artifacts_are_immutable(mgr):
    run_id = approved_run(mgr)
    art, _ = mgr.add_notebook(run_id, OID, "development", DEV_NOTEBOOK.format(behavior="dev_ok"), "t")
    import os
    import stat
    from pathlib import Path

    from dbxauto.artifacts import IntegrityError
    p = Path(art["path"])
    assert not stat.S_IMODE(p.stat().st_mode) & 0o222
    os.chmod(p, 0o644)
    p.write_text("tampered")
    with pytest.raises(IntegrityError):
        mgr.store.read(art["artifact_id"])


def test_restarted_manager_ingests_from_stored_uploads(env):
    from dbxauto.runs import RunManager
    s, fake, mgr = env
    run_id = approved_run(mgr, provision=False)
    mgr.provision(run_id)
    fresh = RunManager(s, fake)
    res = fresh.ingest(run_id)
    assert res.status == "succeeded" and len(res.tables) == 4
