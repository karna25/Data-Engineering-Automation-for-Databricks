"""Offline end-to-end regression and security, failure and recovery probes. Fake Databricks and scripted Claude only: OFFLINE evidence, never LIVE.

The independent evaluator is run as a separate process (`eval/run_evaluation.py`), as the test plan requires; nothing
here imports `eval/` into the runtime.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from helpers import ROOT, fake_for
from test_harness import FakeClaude, build, generic_executor, jobs, started, upload
from dbxauto.config import Settings
from dbxauto.databricks.client import PermissionDenied
from dbxauto.harness import Harness
from dbxauto.ids import run_schemas
from dbxauto.runs import Approval, RunError, RunManager

FIX = ROOT / "sample-data"
PY = sys.executable

spec = importlib.util.spec_from_file_location("export_candidates", ROOT / "tools" / "e2e" / "export_candidates.py")
export_candidates = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export_candidates)


def create(mgr: RunManager, folder: str) -> tuple[str, dict]:
    d = FIX / folder
    run_id, rep = mgr.create_run(instruction="probe", workbook_name="domd.xlsx", workbook=(d / "domd.xlsx").read_bytes(),
                                 files={p.name: p.read_bytes() for p in d.glob("*.csv")})
    return run_id, rep.to_dict()


# ---------------------------------------------------------------------------- T3 / T4: intake and approval gates per fixture
# Expected handling written from the fixture descriptions (not read from eval/ at test time).
GATES = [
    ("negative/n01_missing_column", "in_scope", "validation"),
    ("negative/n03_broken_join_key", "in_scope", "validation"),
    ("negative/n07_workbook_csv_mismatch", "in_scope", "validation"),
    ("scope_cases/s01_one_object", "dev_slice_requires_approval", "approval_required"),
    ("scope_cases/s02_three_objects", "outside_poc_scope", "scope_conflict"),
    ("scope_cases/s03_no_object_inventory", "needs_user_confirmation", "approval_required"),
    ("negative/n02_duplicate_key", "in_scope", None),
    ("negative/n04_bad_decimal", "in_scope", None),
    ("negative/n05_ambiguous_rule", "in_scope", None),
    ("negative/n06_line_rule_violation", "in_scope", None),
    ("negative/n08_null_key", "in_scope", None),
]


@pytest.mark.parametrize("folder,scope,refusal", GATES)
def test_intake_and_approval_gate_per_fixture(mgr, folder, scope, refusal):
    run_id, rep = create(mgr, folder)
    assert rep["scope"] == scope
    if refusal is None:
        mgr.approve(run_id, Approval(approved_by="tester"))
        assert mgr.run(run_id)["status"] == "approved"
    else:
        with pytest.raises(RunError) as e:
            mgr.approve(run_id, Approval(approved_by="tester"))
        assert e.value.code == refusal
        assert mgr.objects(run_id) == []  # nothing approved, nothing created


def test_one_object_slice_runs_with_explicit_dev_slice_approval(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id, _ = create(mgr, "scope_cases/s01_one_object")
    mgr.approve(run_id, Approval(approved_by="tester", allow_dev_slice=True))
    mgr.start(run_id)
    st = h.advance(run_id)
    assert st["status"] == "success" and [o["object_id"] for o in mgr.objects(run_id)] == ["O01"]
    assert len(jobs(mgr, run_id)) == 2


def test_unresolved_inventory_runs_after_the_person_confirms_object_ids(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id, _ = create(mgr, "scope_cases/s03_no_object_inventory")
    mgr.confirm_objects(run_id, ["O01", "O02"], "tester")
    mgr.approve(run_id, Approval(approved_by="tester"))
    mgr.start(run_id)
    assert h.advance(run_id)["status"] == "success"


def test_ambiguous_rule_pauses_for_a_person(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O02"): ["clarify"]})
    run_id, rep = create(mgr, "negative/n05_ambiguous_rule")
    assert "clarification_marker" in {f["code"] for f in rep["findings"]}
    mgr.approve(run_id, Approval(approved_by="tester"))
    mgr.start(run_id)
    st = h.advance(run_id)
    assert mgr.obj(run_id, "O02")["state"] == "awaiting_clarification" and mgr.obj(run_id, "O01")["state"] == "qa_passed"
    assert st["status"] == "awaiting_clarification"


# ---------------------------------------------------------------------------- T12: failure taxonomy
def test_permission_failure_is_blocked_without_any_code_repair(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path, script={("development", "O01"): ["dev_perm"]})

    def executor(source, ctx):
        if "test-behavior: dev_perm" in source:
            raise PermissionDenied("development-sp lacks MODIFY on the curated schema")
        generic_executor(source, ctx)

    fake.executor = executor
    run_id = started(mgr)
    h.advance(run_id)
    o = mgr.obj(run_id, "O01")
    assert o["state"] == "blocked" and "infrastructure/permission" in o["reason"] and o["dev_repairs_used"] == 0
    assert "development_repair" not in claude.roles()
    cls = [e["payload"]["class"] for e in mgr.ledger.events_since(run_id, 0) if e["kind"] == "failure_classified"]
    assert cls == ["infrastructure"]


# ---------------------------------------------------------------------------- T14 / T15 / T17
def test_rerunning_the_same_development_revision_does_not_duplicate_rows(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    table = f"{run_schemas(s.catalog, run_id)['curated']}.t_o01"
    before = list(fake.tables[table])
    dev = jobs(mgr, run_id, "O01", "development")[0]
    mgr.ledger.execute("UPDATE runs SET status = 'running' WHERE run_id = ?", (run_id,))  # probe only: reopen to resubmit
    again = mgr.jobs.submit(run_id, "O01", "development", dev["artifact_id"], mgr.job_params(run_id, "O01", "development", "x"))
    mgr.jobs.poll(again["submission_id"])
    after = fake.tables[table]
    assert again["attempt"] == 2 and again["idempotency_key"] != dev["idempotency_key"]
    assert len(after) == len(before) and len({r["k"] for r in after}) == len(after)


def test_cancellation_stays_pending_until_databricks_confirms(tmp_path, monkeypatch):
    s, fake, mgr, claude, h = build(tmp_path)
    fake.auto_complete = False
    run_id = started(mgr)
    h.advance(run_id)
    monkeypatch.setattr(fake, "cancel_run", lambda run_id, *, as_principal: None)  # the cancel is accepted but not yet applied
    out = mgr.cancel(run_id)
    assert not out["confirmed"] and mgr.run(run_id)["status"] == "cancellation_pending" and len(out["unconfirmed"]) == 2
    for info in fake.runs.values():
        info.state, info.result_state = "TERMINATED", "CANCELED"
    st = h.advance(run_id)
    assert st["status"] == "cancelled" and {o["state"] for o in mgr.objects(run_id)} == {"cancelled"}


def test_two_runs_on_one_fixture_are_isolated(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    first = started(mgr)
    h.advance(first)
    t1 = f"{run_schemas(s.catalog, first)['curated']}.t_o01"
    snapshot = list(fake.tables[t1])
    ev1 = mgr.evidence_detail(first)
    second = started(mgr)
    h.advance(second)
    assert run_schemas(s.catalog, first) != run_schemas(s.catalog, second)
    assert fake.tables[t1] == snapshot
    assert all(fake.read_file(e["evidence_path"], as_principal=s.orchestrator_id) for e in ev1)


# ---------------------------------------------------------------------------- export and independent evaluation (T16)
def _write_expected_into_curated(mgr: RunManager, fake, run_id: str, case: str) -> None:
    """Simulate a correct Development result by placing the independent expected rows in the curated tables.
    Trusted test process only; the runtime never sees these files."""
    curated = run_schemas(mgr.s.catalog, run_id)["curated"]
    targets = {o["object_id"]: o["target_table"] for o in mgr.intake(run_id)["objects"]}
    for oid, target in targets.items():
        with (ROOT / "eval" / "expected_outcomes" / case / f"{oid}.csv").open(newline="", encoding="utf-8") as f:
            rows = [dict(r, _run_id=run_id) for r in csv.DictReader(f)]
        fake.write_table(f"{curated}.{target}", rows, as_principal=mgr.s.development_id)


def evaluate(case: str, folder: Path) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(ROOT / "eval" / "run_evaluation.py"), "--case", case, "--candidates", str(folder)],
                          capture_output=True, text=True, cwd=ROOT)


def test_export_then_independent_evaluation(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    h.advance(run_id)
    _write_expected_into_curated(mgr, fake, run_id, "flagship")
    out = tmp_path / "exports" / run_id
    d = export_candidates.export_run(mgr, run_id, out, case="flagship")
    assert d["evidence"].startswith("MOCK") and {o["status"] for o in d["objects"]} == {"EXPORTED"}
    assert sorted(p.name for p in out.iterdir()) == ["O01.csv", "O02.csv", "candidate.json"]
    res = evaluate("flagship", out)
    assert res.returncode == 0 and res.stdout.count("PASS") == 2, res.stdout
    # A mutated candidate (one decimal drifts) is caught.
    rows = list(csv.DictReader((out / "O02.csv").open()))
    col = next(c for c in rows[0] if c.endswith("_total") or "amount" in c)
    rows[0][col] = str(round(float(rows[0][col]) + 0.01, 2))
    with (out / "O02.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    res = evaluate("flagship", out)
    assert res.returncode == 1 and "DIFFERENT" in res.stdout


def test_evaluator_detects_every_mutation(tmp_path):
    for obj in ("O01", "O02"):
        mut = tmp_path / obj
        subprocess.run([PY, str(ROOT / "eval" / "mutations" / "mutate.py"), str(ROOT / "eval" / "expected_outcomes" / "flagship" / f"{obj}.csv"),
                        str(mut)], check=True, capture_output=True, cwd=ROOT)
        for f in sorted(mut.glob("*.csv")):
            cand = tmp_path / f"cand_{obj}_{f.stem}"
            cand.mkdir()
            (cand / f"{obj}.csv").write_bytes(f.read_bytes())
            res = subprocess.run([PY, str(ROOT / "eval" / "run_evaluation.py"), "--case", "flagship", "--candidates", str(cand),
                                  "--object", obj], capture_output=True, text=True, cwd=ROOT)
            assert res.returncode == 1, (obj, f.stem, res.stdout)


def test_export_refuses_folders_the_runtime_can_read(tmp_path):
    s, fake, mgr, claude, h = build(tmp_path)
    run_id = started(mgr)
    for bad in (s.data_dir / "exports", ROOT / "docs" / "exports", ROOT / "app" / "x"):
        with pytest.raises(export_candidates.ExportRefused):
            export_candidates.export_run(mgr, run_id, bad)


def test_export_cli_is_inert_without_live_access(tmp_path):
    res = subprocess.run([PY, str(ROOT / "tools" / "e2e" / "export_candidates.py"), "--run-id", "r1", "--out", str(tmp_path / "x")],
                         capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 2 and "BLOCKED_LIVE" in res.stderr
