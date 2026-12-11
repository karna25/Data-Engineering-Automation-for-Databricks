"""Run manager: the deterministic business workflow around a run.

It owns approvals, object states, notebook revisions, scans, jobs, evidence, cancellation and signoff.
AI roles (added later) call into it through typed tools; they never bypass it.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import evidence as ev
from .artifacts import ArtifactStore
from .config import Settings
from .databricks.client import DatabricksClient, PermissionDenied
from .ids import new_run_id, run_schemas
from .ingestion import IngestionCapReached, IngestionResult, ingest
from .intake import IntakeReport, run_intake
from .jobs import CapReached, JobService, SubmissionRefused
from .ledger import Ledger, now
from .provisioning import provision_run, volume_path
from .scanner import ScanPolicy, ScanResult, scan_notebook
from .states import RUN_HELD, RUN_TERMINAL, ObjView, check_transition, is_terminal, roll_up, signoff_summary

HUMAN_DECISIONS = {"accept_finding": "qa_failed", "reject_assertion": "qa_failed",
                   "request_development_change": "repairing", "clarify_contract": "contract_ready"}
AGENT_PHASE_MESSAGE = ("Safe checks finished. Planning, notebook generation and Databricks jobs run only when the agent workflow is enabled; "
                       "no Development, QA or job step has started.")


class RunError(Exception):
    """A request the run's state, scope or approval does not allow. `code` is a stable, machine-readable reason."""

    def __init__(self, message: str, code: str = "invalid_state") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class Approval:
    approved_by: str
    acknowledge_caps: bool = True
    allow_dev_slice: bool = False
    allow_expanded_scope: bool = False
    notes: str = ""
    caps: dict = field(default_factory=dict)
    object_ids: list[str] | None = None
    authorize_live: bool = False  # explicit, per-run authorization of live Databricks work and paid Claude calls


class RunManager:
    def __init__(self, settings: Settings, client: DatabricksClient, ledger: Ledger | None = None) -> None:
        self.s = settings
        self.client = client
        self.ledger = ledger or Ledger(settings.ledger_path)
        self.store = ArtifactStore(settings.artifact_dir, self.ledger)
        self.jobs = JobService(settings, client, self.ledger, self.store)
        self.jobs.authorize = lambda run_id: self.require_live_authorization(run_id, "databricks")
        self.synthetic = bool(getattr(client, "synthetic", False))
        self.adapter_provenance = "mock" if self.synthetic else "live"
        self._files: dict[str, dict[str, bytes]] = {}
        self.model_transport = None  # set by the harness; None means no model call can be made (BLOCKED_LIVE)

    # ------------------------------------------------------------------ helpers
    def _event(self, run_id: str, kind: str, object_id: str | None = None, payload: dict | None = None,
               provenance: str = "local") -> None:
        self.ledger.event(run_id, kind, object_id, payload, provenance=provenance)

    def _set_run(self, run_id: str, status: str, reason: str = "") -> None:
        with self.ledger.transaction():
            cur = self.run(run_id)["status"]
            if cur == status:
                return
            self.ledger.execute("UPDATE runs SET status = ? WHERE run_id = ?", (status, run_id))
            self.ledger.execute("INSERT INTO run_transitions (run_id, at, from_status, to_status, reason) VALUES (?,?,?,?,?)",
                                (run_id, now(), cur, status, reason))
            self._event(run_id, "run_status", payload={"from": cur, "to": status, "reason": reason})

    def run(self, run_id: str) -> dict:
        r = self.ledger.one("SELECT * FROM runs WHERE run_id = ?", (run_id,))
        if not r:
            raise RunError(f"unknown run {run_id}", "not_found")
        return r

    def objects(self, run_id: str) -> list[dict]:
        return self.ledger.all("SELECT * FROM objects WHERE run_id = ? ORDER BY object_id", (run_id,))

    def obj(self, run_id: str, object_id: str) -> dict:
        o = self.ledger.one("SELECT * FROM objects WHERE run_id = ? AND object_id = ?", (run_id, object_id))
        if not o:
            raise RunError(f"unknown object {object_id} in run {run_id}", "not_found")
        return o

    def rounds_left(self, o: dict, kind: str) -> int:
        bound = self.s.caps.repair_rounds_per_notebook
        used = o["dev_repairs_used"] if kind == "development" else o["qa_repairs_used"]
        return bound - used

    def set_object_state(self, run_id: str, object_id: str, state: str, reason: str = "", refs: dict | None = None,
                         *, refresh: bool = True, provenance: str | None = None) -> dict:
        with self.ledger.transaction():
            o = self.obj(run_id, object_id)
            check_transition(o["state"], state)
            kind = "qa" if state.startswith("qa") else "development"
            left = self.rounds_left(o, kind)
            if state == "scan_rejected":
                left = min(left, 1 - o["scan_repairs_used"])
            term = is_terminal(state, left)
            self.ledger.execute("UPDATE objects SET state = ?, is_terminal = ?, reason = ? WHERE run_id = ? AND object_id = ?",
                                (state, int(term), reason, run_id, object_id))
            self.ledger.execute("INSERT INTO object_transitions (run_id, object_id, at, from_state, to_state, reason, refs_json) VALUES (?,?,?,?,?,?,?)",
                                (run_id, object_id, now(), o["state"], state, reason, json.dumps(refs or {})))
            prov = provenance or (self.adapter_provenance if refs and "submission_id" in refs else "local")
            self._event(run_id, "object_state", object_id, {"from": o["state"], "to": state, "terminal": term, "reason": reason, **(refs or {})},
                        provenance=prov)
        if refresh:
            self.refresh_status(run_id)
        return self.obj(run_id, object_id)

    # ------------------------------------------------------------------ create + intake
    def create_run(self, *, instruction: str, workbook_name: str, workbook: bytes, files: dict[str, bytes]) -> tuple[str, IntakeReport]:
        run_id = new_run_id()
        while self.ledger.one("SELECT 1 AS x FROM runs WHERE run_id = ?", (run_id,)):
            run_id = new_run_id()
        self.ledger.execute("INSERT INTO runs (run_id, created_at, instruction, status) VALUES (?,?,?,?)", (run_id, now(), instruction, "created"))
        self._event(run_id, "run_created", payload={"instruction": instruction})
        up_dir = self.s.upload_dir / run_id
        up_dir.mkdir(parents=True, exist_ok=True)
        (up_dir / workbook_name).write_bytes(workbook)
        self.store.put(run_id=run_id, artifact_type="upload", produced_by="user", data=workbook, meta={"file": workbook_name})
        for name, data in files.items():
            self.store.put(run_id=run_id, artifact_type="upload", produced_by="user", data=data, meta={"file": name})
        report = run_intake(up_dir / workbook_name, files)
        self.store.put(run_id=run_id, artifact_type="intake_report", produced_by="intake", data=json.dumps(report.to_dict(), indent=2).encode())
        self.ledger.execute("UPDATE runs SET intake_json = ?, scope = ?, n_objects = ? WHERE run_id = ?",
                            (json.dumps(report.to_dict()), report.scope, str(report.n_objects), run_id))
        self._files[run_id] = files
        self._set_run(run_id, "intake_complete", "deterministic intake finished")
        return run_id, report

    def intake(self, run_id: str) -> dict:
        return json.loads(self.run(run_id)["intake_json"] or "{}")

    def confirm_objects(self, run_id: str, object_ids: list[str], confirmed_by: str) -> dict:
        r = self.run(run_id)
        if r["status"] not in {"intake_complete", "awaiting_approval"}:
            raise RunError("objects can be confirmed only before approval", "scope_conflict")
        ids = sorted(set(i.strip() for i in object_ids if i.strip()))
        if not ids:
            raise RunError("at least one object ID is required", "validation")
        rep = self.intake(run_id)
        rep["confirmed_objects"] = {"object_ids": ids, "by": confirmed_by, "at": now()}
        scope = "in_scope" if len(ids) == 2 else ("dev_slice_requires_approval" if len(ids) == 1 else "outside_poc_scope")
        self.ledger.execute("UPDATE runs SET intake_json = ?, scope = ?, n_objects = ? WHERE run_id = ?",
                            (json.dumps(rep), scope, str(len(ids)), run_id))
        self._event(run_id, "objects_confirmed", payload={"object_ids": ids, "scope": scope})
        return rep

    # ------------------------------------------------------------------ approval
    def approval_fingerprint(self) -> str:
        """What an approval covers beyond the object list. A change to any of these needs a fresh approval."""
        basis = {"catalog": self.s.catalog, "workspace_root": self.s.workspace_root, "compute_profile": self.s.compute_profile,
                 "identities": [self.s.orchestrator_id, self.s.development_id, self.s.qa_id],
                 "caps": {k: str(v) for k, v in vars(self.s.caps).items()}}
        return hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()

    def _pending_scope_change(self, run_id: str) -> dict | None:
        rows = self.ledger.all("SELECT seq, kind, payload_json FROM events WHERE run_id = ? AND kind IN ('scope_change', 'approved') ORDER BY seq DESC LIMIT 1",
                               (run_id,))
        if rows and rows[0]["kind"] == "scope_change":
            return json.loads(rows[0]["payload_json"])
        return None

    def approve(self, run_id: str, approval: Approval) -> dict:
        r = self.run(run_id)
        if r["status"] not in {"intake_complete", "awaiting_approval"}:
            raise RunError(f"run is {r['status']}; only an intake-complete run or one awaiting re-approval can be approved")
        rep = self.intake(run_id)
        change = self._pending_scope_change(run_id) if r["status"] == "awaiting_approval" else None
        if change:
            ids = sorted(change["interpreted"])
            n = len(ids)
            scope = "in_scope" if n == 2 else ("dev_slice_requires_approval" if n == 1 else "outside_poc_scope")
        else:
            scope = r["scope"]
            ids = rep.get("confirmed_objects", {}).get("object_ids") or [o["object_id"] for o in rep["objects"]]
        if approval.object_ids is not None and sorted(approval.object_ids) != sorted(ids):
            raise RunError(f"the approval names {sorted(approval.object_ids)} but the run's scope is {sorted(ids)}", "scope_conflict")
        if scope == "needs_user_confirmation":
            raise RunError("confirm the object IDs before approving (N is unresolved)", "approval_required")
        if scope == "dev_slice_requires_approval" and not approval.allow_dev_slice:
            raise RunError("N = 1 needs explicit development-slice approval", "approval_required")
        if scope == "outside_poc_scope" and not approval.allow_expanded_scope:
            raise RunError("N is outside the two-object POC scope; a separate expanded-scope authorization is required", "scope_conflict")
        if not approval.acknowledge_caps:
            raise RunError("the caps must be acknowledged", "approval_required")
        live = self.live_modes()
        if (live["databricks"] or live["paid_claude"]) and not approval.authorize_live:
            raise RunError("this run would use " + " and ".join(k for k, label in (("live Databricks jobs", "databricks"), ("paid Claude calls", "paid_claude"))
                                                                  if live[label]) +
                           "; tick the live authorization for this specific run to approve it", "live_authorization_required")
        # Every intake error blocks approval: file faults and contract-to-file faults (a mapped or joined column that
        # the uploaded CSV does not have) alike. Found by the offline probes on n01 and n03.
        errors = [f for f in rep.get("findings", []) if f["severity"] == "error"]
        if errors:
            raise RunError("intake found file errors that must be fixed before approval: " + "; ".join(e["message"] for e in errors), "validation")
        names = {o["object_id"]: o.get("name") for o in rep.get("objects", [])}
        caps = {k: str(v) for k, v in vars(self.s.caps).items()}
        prior = self.ledger.one("SELECT MAX(version) AS v FROM approvals WHERE run_id = ?", (run_id,))["v"] or 0
        at = dt.datetime.now(dt.timezone.utc)
        envelope = {"version": prior + 1, "kind": "reapproval" if prior else "approval",
                    "approved_by": approval.approved_by, "at": at.isoformat(timespec="milliseconds"),
                    "expires_at": (at + dt.timedelta(hours=self.s.approval_ttl_hours)).isoformat(timespec="milliseconds"),
                    "object_ids": ids, "scope": scope,
                    "schemas": run_schemas(self.s.catalog, run_id),
                    "identities": {"orchestrator": self.s.orchestrator_id, "development": self.s.development_id, "qa": self.s.qa_id},
                    "caps": caps, "model_budget_usd": caps["model_budget_usd"], "compute_profile": self.s.compute_profile,
                    "verification": {"identities": "UNVERIFIED", "privileges": "UNVERIFIED", "compute": "proposed", "caps": "proposed"},
                    "dev_slice": approval.allow_dev_slice, "expanded_scope": approval.allow_expanded_scope,
                    "notes": approval.notes, "fingerprint": self.approval_fingerprint(),
                    "live_authorization": ({**live, "authorized": True, "by": approval.approved_by, "run_id": run_id,
                                            "warehouse_id": self.s.warehouse_id or None, "workspace_root": self.s.workspace_root}
                                           if (live["databricks"] or live["paid_claude"]) else None),
                    "scope_change": change}
        with self.ledger.transaction():
            self.ledger.execute("INSERT INTO approvals (run_id, version, at, approved_by, kind, envelope_json, fingerprint) VALUES (?,?,?,?,?,?,?)",
                                (run_id, envelope["version"], envelope["at"], approval.approved_by, envelope["kind"], json.dumps(envelope),
                                 envelope["fingerprint"]))
            self.ledger.execute("UPDATE runs SET approval_json = ?, scope = ?, n_objects = ? WHERE run_id = ?",
                                (json.dumps(envelope), scope, str(len(ids)), run_id))
            for oid in ids:
                self.ledger.execute("INSERT OR IGNORE INTO objects (run_id, object_id, name, state) VALUES (?,?,?,?)", (run_id, oid, names.get(oid), "pending"))
            self._event(run_id, "approved", payload=envelope)
        for o in self.objects(run_id):
            if o["object_id"] not in ids and not o["is_terminal"]:
                self.set_object_state(run_id, o["object_id"], "skipped", "removed from the approved scope", refresh=False)
        self._set_run(run_id, "approved", f"approval v{envelope['version']} recorded")
        return envelope

    def live_modes(self) -> dict:
        """What this process would do for real: live Databricks (any non-fake adapter) and paid Claude calls."""
        t = self.model_transport
        paid = bool(self.s.paid_calls_enabled and self.s.agent_phase_enabled and (t is None or getattr(t, "provenance", "") == "live"))
        return {"databricks": not self.synthetic, "paid_claude": paid}

    def require_live_authorization(self, run_id: str, what: str) -> None:
        """Defense in depth before any live Databricks action or paid call: the run's current approval must carry an
        explicit live authorization covering it. A fake adapter and a mock transport need none."""
        live = self.live_modes()
        need = (what == "paid_claude" and live["paid_claude"]) or (what == "databricks" and live["databricks"])
        if not need:
            return
        env = self.check_approval(run_id)
        auth = env.get("live_authorization") or {}
        if not (auth.get("authorized") and auth.get(what) and auth.get("run_id") == run_id):
            raise RunError(f"run {run_id} has no live authorization for {what.replace('_', ' ')}; approve it again with the live authorization",
                           "live_authorization_required")

    def check_approval(self, run_id: str) -> dict:
        """Raise unless the run holds a current approval: present, unexpired and matching today's settings."""
        r = self.run(run_id)
        env = json.loads(r["approval_json"] or "null")
        if not env:
            raise RunError("this run has not been approved", "approval_required")
        if env.get("fingerprint") and env["fingerprint"] != self.approval_fingerprint():
            self._set_run(run_id, "awaiting_approval", "caps, identities, catalog or compute changed since approval")
            raise RunError("the caps, identities, catalog or compute profile changed since approval; approve again", "approval_stale")
        if env.get("expires_at") and dt.datetime.fromisoformat(env["expires_at"]) < dt.datetime.now(dt.timezone.utc):
            self._set_run(run_id, "awaiting_approval", "approval expired")
            raise RunError("the approval has expired; approve again", "approval_expired")
        return env

    def reconcile_scope(self, run_id: str, interpreted_object_ids: list[str], dependencies_changed: bool = False,
                        provenance: str = "local") -> bool:
        """Planning reports its object list; any difference sends the run back to awaiting_approval."""
        env = json.loads(self.run(run_id)["approval_json"] or "{}")
        approved = sorted(env.get("object_ids", []))
        if sorted(interpreted_object_ids) != approved or dependencies_changed:
            self._event(run_id, "scope_change", payload={"approved": approved, "interpreted": sorted(interpreted_object_ids),
                                                         "dependencies_changed": dependencies_changed}, provenance=provenance)
            self._set_run(run_id, "awaiting_approval", "interpreted object scope differs from the approved scope")
            return False
        return True

    def record_scope_report(self, run_id: str, object_ids: list[str], dependencies_changed: bool = False, notes: str = "") -> dict:
        """Planning's reported object list, stored for the harness's reconcile_scope step. Changes no run state."""
        env = json.loads(self.run(run_id)["approval_json"] or "{}")
        ids = sorted(set(object_ids))
        self.ledger.execute("INSERT INTO scope_reports (run_id, approval_version, object_ids, dependencies_changed, notes, at) VALUES (?,?,?,?,?,?)",
                            (run_id, env.get("version"), json.dumps(ids), int(dependencies_changed), notes[:1000], now()))
        matches = ids == sorted(env.get("object_ids", [])) and not dependencies_changed
        self._event(run_id, "scope_reported", payload={"object_ids": ids, "dependencies_changed": dependencies_changed,
                                                       "matches_approval": matches, "approval_version": env.get("version")})
        return {"object_ids": ids, "matches_approval": matches}

    def latest_scope_report(self, run_id: str) -> dict | None:
        r = self.ledger.one("SELECT * FROM scope_reports WHERE run_id = ? ORDER BY id DESC LIMIT 1", (run_id,))
        if r:
            r["object_ids"] = json.loads(r["object_ids"])
            r["dependencies_changed"] = bool(r["dependencies_changed"])
        return r

    # ------------------------------------------------------------------ sandbox
    def provision(self, run_id: str) -> dict:
        self._require_running(run_id)
        self.require_live_authorization(run_id, "databricks")
        try:
            return provision_run(self.s, self.client, self.ledger, run_id)
        except PermissionDenied as e:
            self._block_all(run_id, f"provisioning permission denied: {e}")
            raise

    def ingest(self, run_id: str, files: dict[str, bytes] | None = None) -> IngestionResult:
        self._require_running(run_id)
        self.require_live_authorization(run_id, "databricks")
        files = files or self._files.get(run_id) or self._uploaded_files(run_id)
        try:
            res = ingest(self.s, self.client, self.ledger, run_id, files)
        except IngestionCapReached as e:
            self._stop_for_cap(run_id, str(e))
            raise
        return res

    def _uploaded_files(self, run_id: str) -> dict[str, bytes]:
        out = {}
        for a in self.store.list(run_id, artifact_type="upload"):
            meta = json.loads(a["meta_json"] or "{}")
            if meta.get("file", "").endswith(".csv"):
                out[meta["file"]] = self.store.read(a["artifact_id"])
        return out

    def _require_running(self, run_id: str) -> None:
        st = self.run(run_id)["status"]
        if st in {"approved", "awaiting_agent_phase"}:
            self.check_approval(run_id)
            self._set_run(run_id, "running", "approved work started")
            return
        if st != "running":
            raise RunError(f"run is {st}; chargeable work needs a running, approved run", "approval_required")

    # ------------------------------------------------------------------ notebooks
    def scan_policy(self, run_id: str, kind: str, object_id: str) -> ScanPolicy:
        sch = run_schemas(self.s.catalog, run_id)
        ev_dir = volume_path(sch["evidence_volume"], object_id) + "/"
        params = self.job_params(run_id, object_id, kind, "<revision>")
        return ScanPolicy(role=kind, params=params, curated_schema=sch["curated"], evidence_volume_path=ev_dir)

    def job_params(self, run_id: str, object_id: str, kind: str, revision_sha: str) -> dict[str, str]:
        sch = run_schemas(self.s.catalog, run_id)
        p = {"run_id": run_id, "object_id": object_id, "bronze_schema": sch["bronze"], "curated_schema": sch["curated"]}
        if kind == "qa":
            p["qa_revision_sha"] = revision_sha
            p["evidence_path"] = ev.expected_evidence_path(self.s, run_id, object_id, revision_sha)
            last_dev = self.ledger.one("SELECT a.sha256 FROM jobs j JOIN artifacts a ON a.artifact_id = j.artifact_id WHERE j.run_id = ? AND j.object_id = ?"
                                       " AND j.kind = 'development' AND j.result_state = 'SUCCESS' ORDER BY j.submitted_at DESC LIMIT 1", (run_id, object_id))
            p["dev_revision_sha"] = last_dev["sha256"] if last_dev else ""
        else:
            p["dev_revision_sha"] = revision_sha
        return p

    def add_notebook(self, run_id: str, object_id: str, kind: str, source: str, produced_by: str, parent_id: str | None = None) -> tuple[dict, ScanResult]:
        if kind not in {"development", "qa"}:
            raise RunError("kind must be development or qa")
        self.obj(run_id, object_id)
        art = self.store.put(run_id=run_id, object_id=object_id, artifact_type=f"{kind}_notebook", produced_by=produced_by,
                             data=source.encode("utf-8"), parent_id=parent_id)
        result = scan_notebook(source, self.scan_policy(run_id, kind, object_id))
        self.ledger.execute("INSERT INTO scans (artifact_id, at, verdict, findings_json) VALUES (?,?,?,?)",
                            (art["artifact_id"], now(), result.verdict, json.dumps([vars(f) for f in result.findings])))
        self._event(run_id, "notebook_scanned", object_id, {"artifact_id": art["artifact_id"], "verdict": result.verdict,
                                                            "findings": [vars(f) for f in result.findings][:20]})
        self._mark_generated(run_id, object_id, kind)
        if result.verdict != "approved":
            self._to_scanning(run_id, object_id)
            self.set_object_state(run_id, object_id, "scan_rejected", "static scan rejected the notebook",
                                  {"artifact_id": art["artifact_id"]})
        return art, result

    def _mark_generated(self, run_id: str, object_id: str, kind: str) -> None:
        state = self.obj(run_id, object_id)["state"]
        if state == "pending":
            self.set_object_state(run_id, object_id, "contract_ready", "notebook contract available")
            state = "contract_ready"
        target = "dev_generated" if kind == "development" else "qa_generated"
        if state in {"contract_ready", "dev_generated", "qa_generated"} and state != target:
            self.set_object_state(run_id, object_id, target, f"{kind} notebook generated")

    def _to_scanning(self, run_id: str, object_id: str) -> None:
        state = self.obj(run_id, object_id)["state"]
        if state != "scanning":
            self.set_object_state(run_id, object_id, "scanning", "pre-run checks")

    def submit_notebook(self, run_id: str, object_id: str, kind: str, artifact_id: str) -> dict:
        """Import the scanned revision (refused if the imported bytes differ), submit it and record the object as
        running. Does not wait: the watcher observes the job and the harness applies the result."""
        self._require_running(run_id)
        art = self.store.get(artifact_id)
        self.jobs.import_notebook(run_id, artifact_id)
        params = self.job_params(run_id, object_id, kind, art["sha256"])
        self._to_scanning(run_id, object_id)
        try:
            job = self.jobs.submit(run_id, object_id, kind, artifact_id, params)
        except CapReached as e:
            self._stop_for_cap(run_id, str(e))
            raise
        except PermissionDenied as e:
            self.set_object_state(run_id, object_id, "blocked", f"permission: {e}")
            raise
        self.set_object_state(run_id, object_id, "dev_running" if kind == "development" else "qa_running", "job submitted",
                              {"submission_id": job["submission_id"]})
        return job

    def run_notebook(self, run_id: str, object_id: str, kind: str, artifact_id: str, *, wait_seconds: float = 0) -> dict:
        """Import, submit and (optionally) wait. Returns the job row; object state is updated from observations."""
        job = self.submit_notebook(run_id, object_id, kind, artifact_id)
        deadline = time.monotonic() + wait_seconds
        job = self.jobs.poll(job["submission_id"])
        while job["state"] != "TERMINATED" and time.monotonic() < deadline:
            time.sleep(0.2)
            job = self.jobs.poll(job["submission_id"])
        if job["state"] == "TERMINATED":
            self.apply_job_result(job)
        return self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (job["submission_id"],))

    def apply_job_result(self, job: dict) -> str:
        """Apply a terminal job's observed result to its object, once. A second call changes nothing."""
        run_id, oid, kind = job["run_id"], job["object_id"], job["kind"]
        with self.ledger.transaction():
            fresh = self.ledger.one("SELECT applied_at FROM jobs WHERE submission_id = ?", (job["submission_id"],))
            if fresh and fresh["applied_at"]:
                return self.obj(run_id, oid)["state"]
            self.ledger.execute("UPDATE jobs SET applied_at = ? WHERE submission_id = ?", (now(), job["submission_id"]))
        if self.obj(run_id, oid)["is_terminal"]:
            return self.obj(run_id, oid)["state"]  # e.g. cancelled while the job ran; the job keeps its true result
        fc = job["failure_class"]
        if fc == "cancelled":
            return self.set_object_state(run_id, oid, "cancelled", "job cancelled")["state"]
        if fc == "infrastructure":
            return self.set_object_state(run_id, oid, "blocked", f"infrastructure/permission: {job['error']}")["state"]
        if fc == "timeout":
            # Open question OQ-11: a timeout may be platform- or code-caused; it is never repaired automatically.
            return self.set_object_state(run_id, oid, "blocked", "job timed out (not repaired automatically; OQ-11)")["state"]
        if kind == "development":
            if fc is None:
                return self.set_object_state(run_id, oid, "dev_succeeded", "Development job succeeded", {"submission_id": job["submission_id"]})["state"]
            return self.set_object_state(run_id, oid, "dev_failed", f"{fc}: {(job['error'] or '')[:300]}")["state"]
        if fc is not None:
            return self.set_object_state(run_id, oid, "qa_error", f"{fc}: {(job['error'] or '')[:300]}")["state"]
        art = self.store.get(job["artifact_id"])
        out = ev.evaluate(self.s, self.client, self.ledger, run_id=run_id, object_id=oid, qa_revision_sha=art["sha256"],
                          exit_value=job["exit_value"], submission_id=job["submission_id"])
        if out.outcome == "qa_failed":
            # A genuine failure always goes to a person. Record qa_failed without rolling the run up, so the run
            # never shows a terminal status for the instant before awaiting_human_decision.
            self.set_object_state(run_id, oid, "qa_failed", out.reason, {"submission_id": job["submission_id"]}, refresh=False)
            return self.set_object_state(run_id, oid, "awaiting_human_decision", "a person decides what a real QA failure means",
                                         {"submission_id": job["submission_id"]})["state"]
        return self.set_object_state(run_id, oid, out.outcome, out.reason, {"submission_id": job["submission_id"]})["state"]

    def use_repair_round(self, run_id: str, object_id: str, kind: str, scan: bool = False) -> None:
        o = self.obj(run_id, object_id)
        if scan and o["scan_repairs_used"] >= 1:
            raise RunError("a notebook gets at most one security-scan repair")
        if self.rounds_left(o, kind) <= 0:
            raise RunError("repair bound reached")
        col = "dev_repairs_used" if kind == "development" else "qa_repairs_used"
        self.ledger.execute(f"UPDATE objects SET {col} = {col} + 1, scan_repairs_used = scan_repairs_used + ? WHERE run_id = ? AND object_id = ?",
                            (int(scan), run_id, object_id))
        self.set_object_state(run_id, object_id, "repairing" if kind == "development" else "qa_repairing", "repair round started")

    # ------------------------------------------------------------------ stops
    def _block_all(self, run_id: str, reason: str) -> None:
        for o in self.objects(run_id):
            if not o["is_terminal"]:
                self.set_object_state(run_id, o["object_id"], "blocked", reason)

    def _stop_for_cap(self, run_id: str, reason: str) -> None:
        self.ledger.execute("UPDATE runs SET stop_reason = ? WHERE run_id = ?", (f"cap: {reason}", run_id))
        for o in self.objects(run_id):
            if not o["is_terminal"]:
                self.set_object_state(run_id, o["object_id"], "budget_exhausted", reason)
        self.refresh_status(run_id)

    def cancel(self, run_id: str) -> dict:
        r = self.run(run_id)
        if r["status"] in RUN_TERMINAL:
            raise RunError(f"run already ended as {r['status']}")
        self.ledger.execute("UPDATE runs SET stop_reason = 'cancel_requested' WHERE run_id = ?", (run_id,))
        active = self.jobs.active(run_id)
        sent = self.jobs.cancel_all(run_id)
        if not active:
            note = "no Databricks job was active, so no cancel request was sent"
        elif self.synthetic:
            note = f"cancel sent to {len(sent)} job(s) in the fake workspace (no real Databricks job exists)"
        else:
            note = f"cancel sent to {len(sent)} Databricks job(s)"
        self._set_run(run_id, "cancellation_pending", note)
        out = self.confirm_cancellation(run_id)
        out["databricks_cancel"] = note
        out["adapter"] = self.adapter_provenance
        return out

    def confirm_cancellation(self, run_id: str) -> dict:
        for j in self.jobs.active(run_id):
            self.jobs.poll(j["submission_id"])
        unconfirmed = self.jobs.active(run_id)
        if not unconfirmed:
            for o in self.objects(run_id):
                if not o["is_terminal"]:
                    self.set_object_state(run_id, o["object_id"], "cancelled", "run cancelled", refresh=False)
            self.refresh_status(run_id)
        return {"status": self.run(run_id)["status"], "unconfirmed": [j["submission_id"] for j in unconfirmed],
                "confirmed": not unconfirmed}

    # ------------------------------------------------------------------ status
    def refresh_status(self, run_id: str) -> str:
        r = self.run(run_id)
        if r["status"] in RUN_HELD:
            return r["status"]
        cancel = r["stop_reason"] == "cancel_requested"
        confirmed = cancel and not self.jobs.active(run_id)
        cap = (r["stop_reason"] or "").startswith("cap:")
        objs = [ObjView(o["object_id"], o["state"], bool(o["is_terminal"])) for o in self.objects(run_id)]
        status = roll_up(objs, cancel_requested=cancel, cancel_confirmed=confirmed, cap_stopped=cap)
        if status != r["status"]:
            self._set_run(run_id, status, "roll-up")
        return status

    # ------------------------------------------------------------------ signoff
    def signoff(self, run_id: str, object_id: str, decision: str, by: str, notes: str = "") -> dict:
        if decision not in {"pending", "accepted", "rejected"}:
            raise RunError("decision must be pending, accepted or rejected", "validation")
        self.obj(run_id, object_id)
        self.ledger.execute("UPDATE objects SET signoff = ?, signoff_by = ?, signoff_at = ?, signoff_notes = ? WHERE run_id = ? AND object_id = ?",
                            (decision, by, now(), notes, run_id, object_id))
        self._event(run_id, "signoff", object_id, {"decision": decision, "by": by})
        return self.summary(run_id)

    def summary(self, run_id: str) -> dict:
        r = self.run(run_id)
        objs = self.objects(run_id)
        return {
            "run_id": run_id, "status": r["status"], "scope": r["scope"], "n_objects": r["n_objects"],
            "created_at": r["created_at"], "instruction": r["instruction"], "stop_reason": r["stop_reason"],
            "synthetic": self.synthetic,
            "objects": [{k: o[k] for k in ("object_id", "name", "state", "is_terminal", "dev_repairs_used", "qa_repairs_used", "stale",
                                           "signoff", "signoff_by", "signoff_at", "signoff_notes", "reason")} for o in objs],
            "signoff_summary": signoff_summary([o["signoff"] for o in objs]),
            "jobs": {"used": self.jobs.jobs_used(run_id), "cap": self.s.caps.max_notebook_jobs},
            "approval": json.loads(r["approval_json"]) if r["approval_json"] else None,
        }


    # ------------------------------------------------------------------ contracts, clarifications, schemas
    def workbook_path(self, run_id: str) -> Path:
        rep = self.intake(run_id)
        return self.s.upload_dir / run_id / rep["workbook"]

    def approved_object_ids(self, run_id: str) -> list[str]:
        env = json.loads(self.run(run_id)["approval_json"] or "{}")
        return env.get("object_ids", [])

    def object_contract(self, run_id: str, object_id: str) -> tuple[dict, dict]:
        """Return (contract, artifact). The contract is stored once per revision as an immutable artifact."""
        from .contracts import extract_contract
        if object_id not in self.approved_object_ids(run_id):
            raise RunError(f"{object_id} is not in the run's approved scope", "scope_conflict")
        clar = [json.loads(self.store.read(a["artifact_id"])) for a in self.store.list(run_id, object_id, "clarification")]
        contract = extract_contract(self.workbook_path(run_id), object_id, [c for c in clar if c.get("answer")])
        data = json.dumps(contract.to_dict(), indent=2, sort_keys=True, default=str).encode()
        for a in self.store.list(run_id, object_id, "object_contract"):
            if a["sha256"] == hashlib.sha256(data).hexdigest():
                return contract.to_dict(), self.store.get(a["artifact_id"])
        art = self.store.put(run_id=run_id, object_id=object_id, artifact_type="object_contract", produced_by="contract_service", data=data)
        self._event(run_id, "contract_resolved", object_id, {"artifact_id": art["artifact_id"], "sha256": art["sha256"]})
        if self.obj(run_id, object_id)["state"] == "pending":
            self.set_object_state(run_id, object_id, "contract_ready", "object contract resolved", {"artifact_id": art["artifact_id"]})
        return contract.to_dict(), art

    def bronze_schema(self, run_id: str, tables: list[str] | None = None) -> list[dict]:
        row = self.ledger.one("SELECT detail_json FROM ingestions WHERE run_id = ? AND status = 'succeeded' ORDER BY attempt DESC LIMIT 1", (run_id,))
        if not row:
            raise RunError("Bronze has not been loaded for this run")
        out = []
        for t in json.loads(row["detail_json"])["tables"]:
            short = t["table"].rsplit(".", 1)[-1]
            if tables and short not in tables:
                continue
            out.append({"table": t["table"], "source_file": t["file_name"], "rows": t["rows"], "file_sha256": t["sha256"],
                        "columns": [{"name": c, "type": "string", "source_header": h} for h, c in t["columns"].items()],
                        "audit_columns": ["_ingest_run_id", "_ingested_at", "_source_file", "_file_sha256", "_source_row_number"]})
        return out

    def request_clarification(self, run_id: str, object_id: str, question: str, rule_refs: list[str], asked_by: str,
                              provenance: str = "local") -> dict:
        o = self.obj(run_id, object_id)
        if o["state"] not in {"pending", "contract_ready", "awaiting_clarification"}:
            raise RunError(f"clarifications are raised before code generation; {object_id} is {o['state']}")
        body = {"question": question.strip(), "rule_refs": rule_refs, "asked_by": asked_by, "asked_at": now(), "answer": None}
        art = self.store.put(run_id=run_id, object_id=object_id, artifact_type="clarification", produced_by=asked_by,
                             data=json.dumps(body, indent=2).encode())
        if o["state"] == "pending":
            self.set_object_state(run_id, object_id, "contract_ready", "contract under review", provenance=provenance)
        if o["state"] != "awaiting_clarification":
            self.set_object_state(run_id, object_id, "awaiting_clarification", question[:300], {"artifact_id": art["artifact_id"]},
                                  provenance=provenance)
        self._event(run_id, "clarification_requested", object_id, {"artifact_id": art["artifact_id"], "question": question[:500],
                                                                   "rule_refs": rule_refs}, provenance=provenance)
        return {"clarification_id": art["artifact_id"], "state": "awaiting_clarification"}

    def answer_clarification(self, run_id: str, object_id: str, clarification_id: str, answer: str, by: str) -> dict:
        art = self.store.get(clarification_id)
        if art["artifact_type"] != "clarification" or art["object_id"] != object_id or art["run_id"] != run_id:
            raise RunError("unknown clarification for this object", "not_found")
        body = json.loads(self.store.read(clarification_id))
        body.update({"answer": answer.strip(), "answered_by": by, "answered_at": now(), "question_id": clarification_id})
        new = self.store.put(run_id=run_id, object_id=object_id, artifact_type="clarification", produced_by=by,
                             data=json.dumps(body, indent=2).encode(), parent_id=clarification_id)
        open_q = [a for a in self.store.list(run_id, object_id, "clarification")
                  if not json.loads(self.store.read(a["artifact_id"])).get("answer")
                  and not any(json.loads(self.store.read(b["artifact_id"])).get("question_id") == a["artifact_id"]
                              for b in self.store.list(run_id, object_id, "clarification"))]
        if not open_q and self.obj(run_id, object_id)["state"] == "awaiting_clarification":
            self.set_object_state(run_id, object_id, "contract_ready", "clarification answered", {"artifact_id": new["artifact_id"]})
        self._event(run_id, "clarification_answered", object_id, {"artifact_id": new["artifact_id"], "by": by})
        return {"clarification_id": new["artifact_id"], "state": self.obj(run_id, object_id)["state"]}

    # ------------------------------------------------------------------ safe non-AI start
    def adapter_status(self) -> dict:
        """Report adapter configuration without creating or calling anything chargeable."""
        import os
        identities = {"orchestrator": self.s.orchestrator_id, "development": self.s.development_id, "qa": self.s.qa_id}
        if self.synthetic:
            dbx = {"adapter": "fake", "status": "MOCK",
                   "detail": "Built-in fake workspace. Schemas, tables and jobs it reports exist only in this process."}
        elif not self.s.live_enabled:
            dbx = {"adapter": "live", "status": "NOT_CONFIGURED", "detail": "Live Databricks access is disabled."}
        else:
            dbx = {"adapter": "live", "status": "UNVERIFIED",
                   "detail": "Live access is enabled but no permission check has been authorized or run."}
        dbx.update({
            "workspace_host_configured": bool(self.s.host), "workspace_root": self.s.workspace_root,
            "identities": {role: {"id": pid, "status": "UNVERIFIED"} for role, pid in identities.items()},
            "privileges": "UNVERIFIED", "compute_profile": self.s.compute_profile, "compute": "proposed",
            "catalog": self.s.catalog, "creates_nothing": True,
        })
        t = self.model_transport
        if not self.s.agent_phase_enabled:
            model = {"status": "NOT_CONFIGURED", "detail": "The agent workflow is off; no model call can be made."}
        elif t is None:
            model = {"status": "BLOCKED_LIVE", "detail": "No Claude connection is authorized; paid model calls are off."}
        elif getattr(t, "provenance", "") == "mock":
            model = {"status": "MOCK", "detail": "A scripted test double answers model calls; nothing is sent to Anthropic."}
        else:
            model = {"status": "LIVE", "detail": "Paid Claude calls are enabled for this process."}
        model.update({"model": self.s.model_id, "effort": self.s.model_effort, "paid_calls_enabled": self.s.paid_calls_enabled})
        return {"databricks": dbx, "model": model, "agent_phase": "enabled" if self.s.agent_phase_enabled else "NOT_IMPLEMENTED_AGENT_PHASE",
                "test_events": self.test_events_allowed()}

    def test_events_allowed(self) -> bool:
        return self.s.test_events_enabled and self.synthetic

    def _recheck_intake(self, run_id: str) -> dict:
        rep = self.intake(run_id)
        files = self._uploaded_files(run_id)
        fresh = run_intake(self.workbook_path(run_id), files).to_dict()
        before = {"workbook": rep.get("workbook_sha256"), "sources": sorted((x["file_name"], x.get("sha256")) for x in rep.get("sources", [])),
                  "objects": sorted(o["object_id"] for o in rep.get("objects", []))}
        after = {"workbook": fresh.get("workbook_sha256"), "sources": sorted((x["file_name"], x.get("sha256")) for x in fresh.get("sources", [])),
                 "objects": sorted(o["object_id"] for o in fresh.get("objects", []))}
        return {"match": before == after, "workbook_sha256": after["workbook"], "sources": len(after["sources"]),
                "objects": after["objects"]}

    def start(self, run_id: str) -> dict:
        """The safe path: re-run intake, check adapters (creating nothing), then provision and load Bronze
        against the configured adapter. Stops in awaiting_agent_phase; never generates notebooks or submits jobs."""
        r = self.run(run_id)
        if r["status"] == "awaiting_agent_phase" and not self.s.agent_phase_enabled:
            return {"status": r["status"], "steps": [], "message": "already waiting for the agent workflow; nothing was repeated"}
        if r["status"] == "awaiting_agent_phase":
            self._set_run(run_id, "approved", "agent workflow enabled after the safe start")
            r = self.run(run_id)
        if r["status"] != "approved":
            raise RunError(f"run is {r['status']}; only an approved run can start", "approval_required")
        self.check_approval(run_id)
        self._set_run(run_id, "running", "safe non-AI start")
        steps: list[dict] = []

        def step(name: str, status: str, provenance: str, detail: str, **extra) -> None:
            item = {"step": name, "status": status, "provenance": provenance, "detail": detail, **extra}
            steps.append(item)
            self._event(run_id, "start_step", payload=item, provenance=provenance)

        check = self._recheck_intake(run_id)
        if not check["match"]:
            step("intake", "failed", "local", "uploaded files or the workbook no longer match the approved intake", **check)
            self._set_run(run_id, "awaiting_approval", "inputs differ from the approved intake")
            raise RunError("the uploaded inputs no longer match the approved intake; approve again", "approval_stale")
        step("intake", "ok", "local", "deterministic intake re-run; inputs match the approval", **check)

        status = self.adapter_status()
        dbx = status["databricks"]
        step("adapter_check", dbx["status"], "local", "adapter configuration read; nothing was created",
             databricks=dbx["status"], identities="UNVERIFIED", model=status["model"]["status"])

        if self.s.agent_phase_enabled:
            # The harness takes over: authorize -> plan -> reconcile_scope run before any provisioning or Bronze load.
            if self.model_transport is None:
                step("agent_workflow", "BLOCKED_LIVE", "local", "no Claude connection is authorized; nothing further started")
                self._set_run(run_id, "approved", "agent workflow needs an authorized Claude connection")
                raise RunError("the agent workflow needs an authorized Claude connection (BLOCKED_LIVE); nothing was started", "BLOCKED_LIVE")
            step("agent_workflow", "started", "local", "the agent workflow starts with planning and scope reconciliation")
            return {"status": "running", "steps": steps, "message": "The agent workflow is running."}

        if not self.synthetic:
            # Real provisioning or ingestion needs a separate, explicit live authorization that this path does not grant.
            step("provisioning", "NOT_CONFIGURED", "local", "live provisioning needs a separate approval; skipped")
            step("bronze", "NOT_CONFIGURED", "local", "live ingestion needs a separate approval; skipped")
        else:
            if self.ledger.one("SELECT 1 AS x FROM events WHERE run_id = ? AND kind = 'provisioned'", (run_id,)):
                step("provisioning", "MOCK", "mock", "per-run schemas already exist in the fake workspace; not repeated")
            else:
                try:
                    sch = provision_run(self.s, self.client, self.ledger, run_id)
                except PermissionDenied as e:
                    step("provisioning", "failed", "mock", f"permission denied in the fake workspace: {e}")
                    self._set_run(run_id, "blocked", f"provisioning permission denied: {e}")
                    raise
                step("provisioning", "MOCK", "mock", "per-run schemas and volumes created in the fake workspace", schemas=sch)
            loaded = self.ledger.one("SELECT attempt FROM ingestions WHERE run_id = ? AND status = 'succeeded' ORDER BY attempt DESC LIMIT 1", (run_id,))
            if loaded:
                step("bronze", "MOCK", "mock", f"Bronze already loaded on attempt {loaded['attempt']}; not repeated")
            else:
                try:
                    res = ingest(self.s, self.client, self.ledger, run_id, self._files.get(run_id) or self._uploaded_files(run_id))
                except IngestionCapReached as e:
                    step("bronze", "failed", "mock", str(e))
                    self._stop_for_cap(run_id, str(e))
                    raise RunError(str(e), "cap_reached") from e
                if res.status != "succeeded":
                    step("bronze", "failed", "mock", "; ".join(res.errors)[:500], attempt=res.attempt)
                    self._set_run(run_id, "approved", f"Bronze ingestion attempt {res.attempt} failed; start again to retry")
                    return {"status": "approved", "steps": steps, "message": "Bronze ingestion failed; fix the inputs or start again"}
                step("bronze", "MOCK", "mock", f"{len(res.tables)} raw-string tables loaded into the fake workspace", attempt=res.attempt,
                     tables=[t.table for t in res.tables])
        self._event(run_id, "agent_phase_pending", payload={"message": AGENT_PHASE_MESSAGE})
        self._set_run(run_id, "awaiting_agent_phase", "safe checks finished")
        return {"status": "awaiting_agent_phase", "steps": steps, "message": AGENT_PHASE_MESSAGE}

    # ------------------------------------------------------------------ human decisions
    def human_decision(self, run_id: str, object_id: str, decision: str, by: str, notes: str = "") -> dict:
        if decision not in HUMAN_DECISIONS:
            raise RunError(f"decision must be one of {sorted(HUMAN_DECISIONS)}", "validation")
        o = self.obj(run_id, object_id)
        if o["state"] != "awaiting_human_decision":
            raise RunError(f"{object_id} is {o['state']}; a decision is only taken on a real QA failure", "invalid_state")
        to = HUMAN_DECISIONS[decision]
        if decision == "request_development_change":
            if self.rounds_left(o, "development") <= 0:
                raise RunError("the Development repair bound is used up; accept the finding or reject the assertion", "repair_bound")
            self.ledger.execute("UPDATE objects SET dev_repairs_used = dev_repairs_used + 1 WHERE run_id = ? AND object_id = ?",
                                (run_id, object_id))
        if decision == "clarify_contract":
            if not notes.strip():
                raise RunError("a contract clarification needs the clarified rule in the notes", "validation")
            body = {"question": "Contract clarification after a QA finding", "rule_refs": [], "asked_by": "human_decision",
                    "asked_at": now(), "answer": notes.strip(), "answered_by": by, "answered_at": now()}
            self.store.put(run_id=run_id, object_id=object_id, artifact_type="clarification", produced_by=by,
                           data=json.dumps(body, indent=2).encode())
        self.ledger.execute("INSERT INTO human_decisions (run_id, object_id, at, decision, by, notes, from_state, to_state) VALUES (?,?,?,?,?,?,?,?)",
                            (run_id, object_id, now(), decision, by, notes, o["state"], to))
        self._event(run_id, "human_decision", object_id, {"decision": decision, "by": by, "notes": notes[:500], "to": to})
        self.set_object_state(run_id, object_id, to, f"human decision: {decision}")
        return self.summary(run_id)

    # ------------------------------------------------------------------ history and evidence
    def history(self, run_id: str) -> dict:
        self.run(run_id)
        q = lambda sql: self.ledger.all(sql, (run_id,))  # noqa: E731
        return {
            "run_transitions": q("SELECT at, from_status, to_status, reason FROM run_transitions WHERE run_id = ? ORDER BY id"),
            "object_transitions": q("SELECT at, object_id, from_state, to_state, reason FROM object_transitions WHERE run_id = ? ORDER BY id"),
            "approvals": [{**{k: a[k] for k in ("version", "at", "approved_by", "kind")}, "envelope": json.loads(a["envelope_json"])}
                          for a in q("SELECT * FROM approvals WHERE run_id = ? ORDER BY version")],
            "human_decisions": q("SELECT at, object_id, decision, by, notes, from_state, to_state FROM human_decisions WHERE run_id = ? ORDER BY id"),
            "signoffs": [{"at": e["at"], "object_id": e["object_id"], **json.loads(e["payload_json"])}
                         for e in q("SELECT * FROM events WHERE run_id = ? AND kind = 'signoff' ORDER BY seq")],
            "clarifications": [{"clarification_id": a["artifact_id"], "object_id": a["object_id"], **json.loads(self.store.read(a["artifact_id"]))}
                               for a in self.store.list(run_id, artifact_type="clarification")],
        }

    def evidence_detail(self, run_id: str) -> list[dict]:
        self.run(run_id)
        out = []
        for row in self.ledger.all("SELECT * FROM qa_evidence WHERE run_id = ? ORDER BY id", (run_id,)):
            claimed, actual = row.get("claimed_sha256"), row.get("actual_sha256")
            row["hash_status"] = ("verified" if claimed and actual and claimed == actual else
                                  "mismatch" if claimed and actual else "not_checked")
            row["assertions"] = json.loads(row.pop("assertions_json") or "null")
            row["summary"] = json.loads(row.pop("summary_json") or "null")
            row["provenance"] = self.adapter_provenance
            out.append(row)
        return out

    # ------------------------------------------------------------------ labelled test events (before Claude is connected)
    def test_event(self, run_id: str, kind: str, *, object_id: str | None = None, question: str = "",
                   rule_refs: list[str] | None = None, object_ids: list[str] | None = None) -> dict:
        if not self.test_events_allowed():
            raise RunError("test events are only available with the fake workspace", "test_events_disabled")
        st = self.run(run_id)["status"]
        if st not in {"awaiting_agent_phase", "running"}:
            raise RunError(f"run is {st}; test events need a started run", "invalid_state")
        if kind == "clarification":
            if not object_id or not question.strip():
                raise RunError("a clarification test event needs object_id and question", "validation")
            return self.request_clarification(run_id, object_id, f"[TEST EVENT] {question.strip()}", rule_refs or [], "test-event",
                                              provenance="test")
        if kind == "scope_change":
            ids = sorted(set(object_ids or []))
            if not ids:
                raise RunError("a scope-change test event needs object_ids", "validation")
            same = self.reconcile_scope(run_id, ids, provenance="test")
            return {"status": self.run(run_id)["status"], "scope_changed": not same}
        raise RunError("kind must be clarification or scope_change", "validation")

    # ------------------------------------------------------------------ restart
    def reconcile_on_startup(self) -> list[dict]:
        """After a server restart: re-observe active jobs, settle pending cancellations, and send runs that were
        interrupted mid-start back to `approved` so the user can start them again."""
        done = []
        for r in self.ledger.all("SELECT run_id, status FROM runs WHERE status IN ('running', 'cancellation_pending')"):
            run_id = r["run_id"]
            lost = []
            try:
                self.jobs.reconcile(run_id)
            except KeyError:
                pass
            for j in self.jobs.active(run_id):
                try:
                    self.jobs.poll(j["submission_id"])
                except KeyError:
                    self.ledger.execute("UPDATE jobs SET state = 'TERMINATED', result_state = 'UNKNOWN', failure_class = 'infrastructure',"
                                        " error = ?, finished_at = ? WHERE submission_id = ?",
                                        ("job not found by the adapter after a restart", now(), j["submission_id"]))
                    lost.append(j["submission_id"])
                    self.apply_job_result(self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (j["submission_id"],)))
            if r["status"] == "cancellation_pending":
                self.confirm_cancellation(run_id)
            elif not self.s.agent_phase_enabled and not self.jobs.active(run_id) and self.run(run_id)["status"] == "running":
                self._set_run(run_id, "approved", "interrupted by a server restart; start again")
            self._event(run_id, "reconciled_after_restart", payload={"lost_jobs": lost, "status": self.run(run_id)["status"]})
            done.append({"run_id": run_id, "status": self.run(run_id)["status"], "lost_jobs": lost})
        return done
