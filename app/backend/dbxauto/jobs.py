"""Notebook import and Databricks job submission, polling, cancellation and restart reconciliation."""
from __future__ import annotations

import datetime as dt
import json
import uuid

from .artifacts import ArtifactStore, sha256
from .config import Settings
from .databricks.client import DatabricksClient, PermissionDenied
from .ledger import Ledger, now

KIND_ROLE = {"development": "development_notebook", "qa": "qa_notebook"}


def canonical_notebook(text: str) -> str:
    """Notebook text as compared after a workspace round trip. Databricks export normalizes line endings and the blank
    lines around cell separators; every non-blank line, in order, must still match the approved revision exactly."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(ln for ln in lines if ln)


def same_notebook(exported: str, approved: str) -> bool:
    return sha256(canonical_notebook(exported).encode("utf-8")) == sha256(canonical_notebook(approved).encode("utf-8"))


class SubmissionRefused(Exception):
    """A pre-submission check failed; nothing was sent to Databricks and nothing counts toward caps."""


class CapReached(SubmissionRefused):
    pass


def notebook_path(settings: Settings, run_id: str, object_id: str, kind: str, sha: str) -> str:
    return f"{settings.workspace_root}/{run_id}/{object_id}/{kind}_{sha[:12]}"


class JobService:
    def __init__(self, settings: Settings, client: DatabricksClient, ledger: Ledger, store: ArtifactStore) -> None:
        self.s, self.client, self.ledger, self.store = settings, client, ledger, store
        self.authorize = lambda run_id: None  # RunManager installs the live-authorization check

    # ------------------------------------------------------------------ import
    def import_notebook(self, run_id: str, artifact_id: str) -> str:
        art = self.store.get(artifact_id)
        kind = {v: k for k, v in KIND_ROLE.items()}.get(art["artifact_type"])
        if kind is None:
            raise SubmissionRefused(f"{artifact_id} is not a notebook")
        scan = self.ledger.one("SELECT verdict FROM scans WHERE artifact_id = ? ORDER BY id DESC LIMIT 1", (artifact_id,))
        if not scan or scan["verdict"] != "approved":
            raise SubmissionRefused(f"{artifact_id} has not passed the static scan")
        source = self.store.read(artifact_id).decode("utf-8")
        if sha256(source.encode("utf-8")) != art["sha256"]:
            raise SubmissionRefused("stored notebook does not match its recorded revision hash")
        self.authorize(run_id)
        path = notebook_path(self.s, run_id, art["object_id"], kind, art["sha256"])
        self.client.import_notebook(path, source, as_principal=self.s.orchestrator_id)
        if not same_notebook(self.client.notebook_source(path), source):
            raise SubmissionRefused("imported notebook does not match the approved revision hash")
        self.ledger.event(run_id, "notebook_imported", art["object_id"], {"artifact_id": artifact_id, "path": path},
                          synthetic=getattr(self.client, "synthetic", False))
        return path

    # ------------------------------------------------------------------ caps
    def jobs_used(self, run_id: str) -> int:
        return self.ledger.one("SELECT COUNT(*) AS n FROM jobs WHERE run_id = ? AND COALESCE(result_state, '') != 'NOT_SUBMITTED'", (run_id,))["n"]

    def elapsed_minutes(self, run_id: str) -> float:
        first = self.ledger.one("SELECT MIN(submitted_at) AS t FROM jobs WHERE run_id = ?", (run_id,))["t"]
        if not first:
            return 0.0
        return (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(first)).total_seconds() / 60

    # ------------------------------------------------------------------ submit
    def submit(self, run_id: str, object_id: str, kind: str, artifact_id: str, params: dict[str, str], *, retry_of: str | None = None) -> dict:
        run = self.ledger.one("SELECT status FROM runs WHERE run_id = ?", (run_id,))
        if not run or run["status"] != "running":
            raise SubmissionRefused(f"run {run_id} is not running")
        art = self.store.get(artifact_id)
        if art["artifact_type"] != KIND_ROLE[kind] or art["object_id"] != object_id:
            raise SubmissionRefused("artifact does not match the requested notebook kind/object")
        run_as = self.s.development_id if kind == "development" else self.s.qa_id
        if run_as == self.s.orchestrator_id:
            raise SubmissionRefused("generated notebooks may never run as the orchestrator principal")
        if kind == "qa":
            ok = self.ledger.one("SELECT 1 AS x FROM jobs WHERE run_id = ? AND object_id = ? AND kind = 'development' AND result_state = 'SUCCESS'",
                                 (run_id, object_id))
            if not ok:
                raise SubmissionRefused("QA may run only after the Development notebook succeeded")
        prefix = f"{run_id}:{object_id}:{kind}:{art['sha256'][:16]}:"
        prior = self.ledger.one("SELECT COUNT(*) AS n FROM jobs WHERE idempotency_key LIKE ?", (prefix + "%",))["n"]
        attempt = prior + 1
        key = f"{prefix}{attempt}"
        if self.jobs_used(run_id) >= self.s.caps.max_notebook_jobs:
            raise CapReached(f"notebook job cap of {self.s.caps.max_notebook_jobs} reached")
        if self.elapsed_minutes(run_id) + self.s.caps.job_timeout_minutes > self.s.caps.run_elapsed_minutes:
            raise CapReached("not enough elapsed time left in the run for another job")
        self.authorize(run_id)
        path = notebook_path(self.s, run_id, object_id, kind, art["sha256"])
        # Re-check the workspace copy right before submission, so a notebook changed after import never runs.
        try:
            current = self.client.notebook_source(path)
        except (KeyError, FileNotFoundError):
            raise SubmissionRefused("the notebook is not imported at its approved path") from None
        if not same_notebook(current, self.store.read(artifact_id).decode("utf-8")):
            raise SubmissionRefused("the workspace notebook differs from the approved revision; it was not submitted")
        sub_id = f"sub-{uuid.uuid4().hex[:12]}"
        self.ledger.execute(
            "INSERT INTO jobs (submission_id, idempotency_key, run_id, object_id, kind, artifact_id, run_as, state, submitted_at, attempt)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)", (sub_id, key, run_id, object_id, kind, artifact_id, run_as, "SUBMITTING", now(), attempt))
        try:
            rid = self.client.submit_run(notebook_path=path, params=params, run_as=run_as, idempotency_key=key,
                                         timeout_seconds=self.s.caps.job_timeout_minutes * 60, as_principal=self.s.orchestrator_id)
        except PermissionDenied as e:
            self.ledger.execute("UPDATE jobs SET state = 'TERMINATED', result_state = 'FAILED', error = ?, failure_class = 'infrastructure', finished_at = ? WHERE submission_id = ?",
                                (str(e), now(), sub_id))
            raise
        self.ledger.execute("UPDATE jobs SET databricks_run_id = ?, state = 'PENDING' WHERE submission_id = ?", (rid, sub_id))
        self.ledger.event(run_id, "job_submitted", object_id, {"submission_id": sub_id, "kind": kind, "databricks_run_id": rid,
                                                               "run_as": run_as, "retry_of": retry_of},
                          synthetic=getattr(self.client, "synthetic", False))
        return self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (sub_id,))

    # ------------------------------------------------------------------ poll / classify
    @staticmethod
    def classify(result_state: str | None, error: str | None) -> str | None:
        if result_state == "SUCCESS":
            return None
        if result_state == "CANCELED":
            return "cancelled"
        if result_state == "TIMEDOUT":
            return "timeout"  # open question OQ-11: code-caused versus platform-caused
        e = (error or "").upper()
        if any(k in e for k in ("PERMISSION_DENIED", "UNAUTHORIZED", "FORBIDDEN", "QUOTA", "UNAVAILABLE", "NETWORK")):
            return "infrastructure"
        # Databricks reports every exception raised by notebook code as "INTERNAL_ERROR ... Task notebook failed
        # with message: Workload failed" (live run r20261211777q: an AnalysisException from df.cache()). That is the
        # notebook's own failure, so it is repairable; only an INTERNAL_ERROR without it is the platform's.
        if "TASK NOTEBOOK FAILED" in e or "WORKLOAD FAILED" in e or "TRACEBACK" in e:
            return "code_exception"
        if any(k in e for k in ("CLUSTER", "INTERNAL_ERROR")):
            return "infrastructure"
        return "code_exception"

    def poll(self, submission_id: str, observer: str = "backend") -> dict:
        job = self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (submission_id,))
        if job["state"] == "TERMINATED" or not job["databricks_run_id"]:
            return job
        info = self.client.get_run(job["databricks_run_id"], as_principal=self.s.orchestrator_id)
        if info.state != job["state"]:
            fc = self.classify(info.result_state, info.error) if info.state == "TERMINATED" else None
            self.ledger.execute(
                "UPDATE jobs SET state = ?, result_state = ?, exit_value = ?, error = ?, failure_class = ?, finished_at = ? WHERE submission_id = ?",
                (info.state, info.result_state, info.exit_value, (info.error or "")[:4000] or None, fc,
                 now() if info.state == "TERMINATED" else None, submission_id))
            self.ledger.execute("INSERT INTO job_observations (submission_id, observed_at, state, result_state, error_excerpt, observer) VALUES (?,?,?,?,?,?)",
                                (submission_id, now(), info.state, info.result_state, (info.error or "")[:500] or None, observer))
            self.ledger.event(job["run_id"], "job_state", job["object_id"], {"submission_id": submission_id, "state": info.state,
                                                                           "result_state": info.result_state, "failure_class": fc},
                              synthetic=getattr(self.client, "synthetic", False))
        return self.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (submission_id,))

    def active(self, run_id: str) -> list[dict]:
        return self.ledger.all("SELECT * FROM jobs WHERE run_id = ? AND state != 'TERMINATED'", (run_id,))

    def cancel_all(self, run_id: str) -> list[str]:
        sent = []
        for job in self.active(run_id):
            if job["databricks_run_id"]:
                self.client.cancel_run(job["databricks_run_id"], as_principal=self.s.orchestrator_id)
                sent.append(job["submission_id"])
        # Only a request that actually reached the adapter carries the adapter's provenance.
        prov = ("mock" if getattr(self.client, "synthetic", False) else "live") if sent else "local"
        self.ledger.event(run_id, "cancel_requested", payload={"submissions": sent}, provenance=prov)
        return sent

    def reconcile(self, run_id: str) -> list[str]:
        """After a restart: attach lost run IDs by idempotency key instead of resubmitting."""
        fixed = []
        for job in self.ledger.all("SELECT * FROM jobs WHERE run_id = ? AND databricks_run_id IS NULL AND state = 'SUBMITTING'", (run_id,)):
            info = self.client.find_run_by_key(job["idempotency_key"], as_principal=self.s.orchestrator_id)
            if info:
                self.ledger.execute("UPDATE jobs SET databricks_run_id = ?, state = ? WHERE submission_id = ?",
                                    (info.run_id, info.state, job["submission_id"]))
                fixed.append(job["submission_id"])
            else:
                self.ledger.execute("UPDATE jobs SET state = 'TERMINATED', result_state = 'NOT_SUBMITTED', finished_at = ? WHERE submission_id = ?",
                                    (now(), job["submission_id"]))
        for job in self.active(run_id):
            self.poll(job["submission_id"])
        if fixed:
            self.ledger.event(run_id, "reconciled", payload={"submissions": fixed})
        return fixed

    @staticmethod
    def parse_exit(job: dict) -> dict | None:
        try:
            return json.loads(job["exit_value"]) if job.get("exit_value") else None
        except json.JSONDecodeError:
            return None
