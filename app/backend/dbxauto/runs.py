"""Run manager: the deterministic business workflow around a run.

It owns approvals, object states, notebook revisions, scans, jobs, evidence, cancellation and signoff.
AI roles (added later) call into it through typed tools; they never bypass it.
"""
from __future__ import annotations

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
from .states import ObjView, check_transition, is_terminal, roll_up, signoff_summary


class RunError(Exception):
    pass


@dataclass
class Approval:
    approved_by: str
    acknowledge_caps: bool = True
    allow_dev_slice: bool = False
    allow_expanded_scope: bool = False
    notes: str = ""
    caps: dict = field(default_factory=dict)


class RunManager:
    def __init__(self, settings: Settings, client: DatabricksClient, ledger: Ledger | None = None) -> None:
        self.s = settings
        self.client = client
        self.ledger = ledger or Ledger(settings.ledger_path)
        self.store = ArtifactStore(settings.artifact_dir, self.ledger)
        self.jobs = JobService(settings, client, self.ledger, self.store)
        self.synthetic = bool(getattr(client, "synthetic", False))
        self._files: dict[str, dict[str, bytes]] = {}

    # ------------------------------------------------------------------ helpers
    def _event(self, run_id: str, kind: str, object_id: str | None = None, payload: dict | None = None) -> None:
        self.ledger.event(run_id, kind, object_id, payload, synthetic=self.synthetic)

    def _set_run(self, run_id: str, status: str, reason: str = "") -> None:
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
            raise RunError(f"unknown run {run_id}")
        return r

    def objects(self, run_id: str) -> list[dict]:
        return self.ledger.all("SELECT * FROM objects WHERE run_id = ? ORDER BY object_id", (run_id,))

    def obj(self, run_id: str, object_id: str) -> dict:
        o = self.ledger.one("SELECT * FROM objects WHERE run_id = ? AND object_id = ?", (run_id, object_id))
        if not o:
            raise RunError(f"unknown object {object_id} in run {run_id}")
        return o

    def rounds_left(self, o: dict, kind: str) -> int:
        bound = self.s.caps.repair_rounds_per_notebook
        used = o["dev_repairs_used"] if kind == "development" else o["qa_repairs_used"]
        return bound - used

    def set_object_state(self, run_id: str, object_id: str, state: str, reason: str = "", refs: dict | None = None) -> dict:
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
        self._event(run_id, "object_state", object_id, {"from": o["state"], "to": state, "terminal": term, "reason": reason})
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
            raise RunError("objects can be confirmed only before approval")
        ids = sorted(set(i.strip() for i in object_ids if i.strip()))
        if not ids:
            raise RunError("at least one object ID is required")
        rep = self.intake(run_id)
        rep["confirmed_objects"] = {"object_ids": ids, "by": confirmed_by, "at": now()}
        scope = "in_scope" if len(ids) == 2 else ("dev_slice_requires_approval" if len(ids) == 1 else "outside_poc_scope")
        self.ledger.execute("UPDATE runs SET intake_json = ?, scope = ?, n_objects = ? WHERE run_id = ?",
                            (json.dumps(rep), scope, str(len(ids)), run_id))
        self._event(run_id, "objects_confirmed", payload={"object_ids": ids, "scope": scope})
        return rep

    # ------------------------------------------------------------------ approval
    def approve(self, run_id: str, approval: Approval) -> dict:
        r = self.run(run_id)
        if r["status"] not in {"intake_complete", "awaiting_approval"}:
            raise RunError(f"run is {r['status']}; only an intake-complete run can be approved")
        rep = self.intake(run_id)
        scope = r["scope"]
        if scope == "needs_user_confirmation":
            raise RunError("confirm the object IDs before approving (N is unresolved)")
        if scope == "dev_slice_requires_approval" and not approval.allow_dev_slice:
            raise RunError("N = 1 needs explicit development-slice approval")
        if scope == "outside_poc_scope" and not approval.allow_expanded_scope:
            raise RunError("N is outside the two-object POC scope; a separate expanded-scope authorization is required")
        if not approval.acknowledge_caps:
            raise RunError("the caps must be acknowledged")
        errors = [f for f in rep.get("findings", []) if f["severity"] == "error" and f["code"] in {"declared_source_missing", "ragged_row", "header_collision", "empty_header", "reserved_column", "empty_file"}]
        if errors:
            raise RunError("intake found file errors that must be fixed before approval: " + "; ".join(e["message"] for e in errors))
        ids = rep.get("confirmed_objects", {}).get("object_ids") or [o["object_id"] for o in rep["objects"]]
        names = {o["object_id"]: o.get("name") for o in rep.get("objects", [])}
        caps = {k: str(v) for k, v in vars(self.s.caps).items()}
        envelope = {"approved_by": approval.approved_by, "at": now(), "object_ids": ids, "scope": scope,
                    "schemas": run_schemas(self.s.catalog, run_id),
                    "identities": {"orchestrator": self.s.orchestrator_id, "development": self.s.development_id, "qa": self.s.qa_id},
                    "caps": caps, "dev_slice": approval.allow_dev_slice, "expanded_scope": approval.allow_expanded_scope,
                    "notes": approval.notes}
        self.ledger.execute("UPDATE runs SET approval_json = ? WHERE run_id = ?", (json.dumps(envelope), run_id))
        for oid in ids:
            self.ledger.execute("INSERT OR IGNORE INTO objects (run_id, object_id, name, state) VALUES (?,?,?,?)", (run_id, oid, names.get(oid), "pending"))
        self._event(run_id, "approved", payload=envelope)
        self._set_run(run_id, "running", "run approved")
        return envelope

    def reconcile_scope(self, run_id: str, interpreted_object_ids: list[str], dependencies_changed: bool = False) -> bool:
        """Planning reports its object list; any difference sends the run back to awaiting_approval."""
        env = json.loads(self.run(run_id)["approval_json"] or "{}")
        approved = sorted(env.get("object_ids", []))
        if sorted(interpreted_object_ids) != approved or dependencies_changed:
            self._event(run_id, "scope_change", payload={"approved": approved, "interpreted": sorted(interpreted_object_ids),
                                                         "dependencies_changed": dependencies_changed})
            self._set_run(run_id, "awaiting_approval", "interpreted object scope differs from the approved scope")
            return False
        return True

    # ------------------------------------------------------------------ sandbox
    def provision(self, run_id: str) -> dict:
        self._require_running(run_id)
        try:
            return provision_run(self.s, self.client, self.ledger, run_id)
        except PermissionDenied as e:
            self._block_all(run_id, f"provisioning permission denied: {e}")
            raise

    def ingest(self, run_id: str, files: dict[str, bytes] | None = None) -> IngestionResult:
        self._require_running(run_id)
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
        if st != "running":
            raise RunError(f"run is {st}; chargeable work needs a running, approved run")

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

    def run_notebook(self, run_id: str, object_id: str, kind: str, artifact_id: str, *, wait_seconds: float = 0) -> dict:
        """Import, submit and (optionally) wait. Returns the job row; object state is updated from observations."""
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
        deadline = time.monotonic() + wait_seconds
        job = self.jobs.poll(job["submission_id"])
        while job["state"] != "TERMINATED" and time.monotonic() < deadline:
            time.sleep(0.2)
            job = self.jobs.poll(job["submission_id"])
        if job["state"] == "TERMINATED":
            self.apply_job_result(job)
        return self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (job["submission_id"],))

    def apply_job_result(self, job: dict) -> str:
        run_id, oid, kind = job["run_id"], job["object_id"], job["kind"]
        fc = job["failure_class"]
        if fc == "cancelled":
            return self.set_object_state(run_id, oid, "cancelled", "job cancelled")["state"]
        if fc == "infrastructure":
            return self.set_object_state(run_id, oid, "blocked", f"infrastructure/permission: {job['error']}")["state"]
        if kind == "development":
            if fc is None:
                return self.set_object_state(run_id, oid, "dev_succeeded", "Development job succeeded", {"submission_id": job["submission_id"]})["state"]
            return self.set_object_state(run_id, oid, "dev_failed", f"{fc}: {(job['error'] or '')[:300]}")["state"]
        if fc is not None:
            return self.set_object_state(run_id, oid, "qa_error", f"{fc}: {(job['error'] or '')[:300]}")["state"]
        art = self.store.get(job["artifact_id"])
        out = ev.evaluate(self.s, self.client, self.ledger, run_id=run_id, object_id=oid, qa_revision_sha=art["sha256"],
                          exit_value=job["exit_value"], submission_id=job["submission_id"])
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
        if r["status"] in {"success", "partial_success", "failed", "blocked", "cancelled", "budget_exhausted"}:
            raise RunError(f"run already ended as {r['status']}")
        self.ledger.execute("UPDATE runs SET stop_reason = 'cancel_requested' WHERE run_id = ?", (run_id,))
        sent = self.jobs.cancel_all(run_id)
        self._set_run(run_id, "cancellation_pending", f"cancel sent to {len(sent)} active job(s)")
        return self.confirm_cancellation(run_id)

    def confirm_cancellation(self, run_id: str) -> dict:
        for j in self.jobs.active(run_id):
            self.jobs.poll(j["submission_id"])
        unconfirmed = self.jobs.active(run_id)
        if not unconfirmed:
            for o in self.objects(run_id):
                if not o["is_terminal"]:
                    self.set_object_state(run_id, o["object_id"], "cancelled", "run cancelled")
            self.refresh_status(run_id)
        return {"status": self.run(run_id)["status"], "unconfirmed": [j["submission_id"] for j in unconfirmed]}

    # ------------------------------------------------------------------ status
    def refresh_status(self, run_id: str) -> str:
        r = self.run(run_id)
        if r["status"] in {"created", "intake_complete", "awaiting_approval"}:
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
            raise RunError("decision must be pending, accepted or rejected")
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
            raise RunError(f"{object_id} is not in the run's approved scope")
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

    def request_clarification(self, run_id: str, object_id: str, question: str, rule_refs: list[str], asked_by: str) -> dict:
        o = self.obj(run_id, object_id)
        if o["state"] not in {"pending", "contract_ready", "awaiting_clarification"}:
            raise RunError(f"clarifications are raised before code generation; {object_id} is {o['state']}")
        body = {"question": question.strip(), "rule_refs": rule_refs, "asked_by": asked_by, "asked_at": now(), "answer": None}
        art = self.store.put(run_id=run_id, object_id=object_id, artifact_type="clarification", produced_by=asked_by,
                             data=json.dumps(body, indent=2).encode())
        if o["state"] == "pending":
            self.set_object_state(run_id, object_id, "contract_ready", "contract under review")
        if o["state"] != "awaiting_clarification":
            self.set_object_state(run_id, object_id, "awaiting_clarification", question[:300], {"artifact_id": art["artifact_id"]})
        self._event(run_id, "clarification_requested", object_id, {"artifact_id": art["artifact_id"], "question": question[:500]})
        return {"clarification_id": art["artifact_id"], "state": "awaiting_clarification"}

    def answer_clarification(self, run_id: str, object_id: str, clarification_id: str, answer: str, by: str) -> dict:
        art = self.store.get(clarification_id)
        if art["artifact_type"] != "clarification" or art["object_id"] != object_id or art["run_id"] != run_id:
            raise RunError("unknown clarification for this object")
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
