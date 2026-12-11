"""FastAPI application: agentic entry points for the UI plus business endpoints.

Local single-user POC: bind to 127.0.0.1 only; CORS allows the local UI origin only.
"""
from __future__ import annotations

import asyncio
import collections
import json
import os
import queue
import re
import threading
import time
from dataclasses import asdict
from urllib.parse import unquote

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings
from .artifacts import IntegrityError
from .databricks.client import LiveDisabled, PermissionDenied
from .databricks.fake import FakeDatabricks
from .ingestion import IngestionCapReached
from .jobs import SubmissionRefused
from .runs import Approval, RunError, RunManager
from .states import RUN_TERMINAL, TransitionError

def local_origins() -> list[str]:
    port = os.environ.get("DBXAUTO_FRONTEND_PORT", "5173").strip() or "5173"
    ports = sorted({"5173", port})
    return [f"http://{h}:{p}" for p in ports for h in ("127.0.0.1", "localhost")]


LOCAL_ORIGINS = local_origins()


class ConfirmObjects(BaseModel):
    object_ids: list[str]
    confirmed_by: str = "local-user"


class ApproveBody(BaseModel):
    approved_by: str = "local-user"
    object_ids: list[str] | None = None
    acknowledge_caps: bool = True
    allow_dev_slice: bool = False
    allow_expanded_scope: bool = False
    authorize_live: bool = False
    notes: str = ""


class NotebookBody(BaseModel):
    kind: str = Field(pattern="^(development|qa)$")
    source: str
    produced_by: str = "user"
    parent_id: str | None = None


class RunNotebookBody(BaseModel):
    kind: str = Field(pattern="^(development|qa)$")
    artifact_id: str
    wait_seconds: float = 0


class ClarificationAnswer(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)
    by: str = "local-user"


class DecisionBody(BaseModel):
    decision: str = Field(pattern="^(accept_finding|reject_assertion|request_development_change|clarify_contract)$")
    by: str = "local-user"
    notes: str = Field(default="", max_length=4000)


class TestEventBody(BaseModel):
    kind: str = Field(pattern="^(clarification|scope_change)$")
    object_id: str | None = None
    question: str = Field(default="", max_length=2000)
    rule_refs: list[str] = []
    object_ids: list[str] | None = None


class SignoffBody(BaseModel):
    decision: str = Field(pattern="^(pending|accepted|rejected)$")
    by: str = "local-user"
    notes: str = ""


def default_manager(settings: Settings | None = None) -> RunManager:
    settings = settings or Settings()
    if settings.live_enabled:
        # Live workspace. Constructing the adapter makes no billable call; every live action still needs the run's
        # explicit live authorization. A configuration gap stops startup with a message naming the missing setting.
        from .databricks.live import LiveDatabricks
        return RunManager(settings, LiveDatabricks(settings))
    fake = FakeDatabricks()
    fake.grant_catalog(settings.orchestrator_id, "USE CATALOG", "CREATE SCHEMA")
    for p in (settings.development_id, settings.qa_id):
        fake.grant_catalog(p, "USE CATALOG")
    fake.allow_run_as(settings.orchestrator_id, settings.development_id, settings.qa_id)
    return RunManager(settings, fake)


STATUS_FOR = {"not_found": 404, "validation": 400, "test_events_disabled": 403, "cap_reached": 409, "BLOCKED_LIVE": 503}
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()-]{0,127}$")
EVAL_PATH = re.compile(r"(^|[/\\=&?])eval([/\\&?#]|$)", re.IGNORECASE)


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, {"code": code, "message": message})


def safe_upload_name(raw: str | None) -> str:
    """Reduce a client filename to a safe basename, or refuse it. eval/ paths are refused outright."""
    name = (raw or "").replace("\\", "/")
    if EVAL_PATH.search("/" + name):
        raise error(403, "eval_path_denied", "files from eval/ are never accepted")
    if "\x00" in name or ".." in name.split("/"):
        raise error(400, "invalid_upload", f"unsafe file name {raw!r}")
    base = name.rsplit("/", 1)[-1].strip()
    if not SAFE_NAME.match(base):
        raise error(400, "invalid_upload", f"unsupported file name {raw!r}")
    return base


async def read_limited(f: UploadFile, limit: int) -> bytes:
    chunks, total = [], 0
    while chunk := await f.read(1024 * 1024):
        total += len(chunk)
        if total > limit:
            raise error(413, "upload_too_large", f"{f.filename} is larger than {limit // (1024 * 1024)} MB")
        chunks.append(chunk)
    return b"".join(chunks)


class Dispatcher:
    """Advances harness runs off the request thread. `sync` mode advances inline (used by tests)."""

    def __init__(self, harness, mode: str = "thread") -> None:
        self.harness, self.mode = harness, mode
        self._q: queue.Queue[str] = queue.Queue()
        self._thread: threading.Thread | None = None

    def kick(self, run_id: str) -> None:
        if self.harness is None:
            return
        if self.mode == "sync":
            self._advance(run_id)
            return
        self._q.put(run_id)
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="harness-dispatcher", daemon=True)
            self._thread.start()

    def _advance(self, run_id: str) -> None:
        try:
            self.harness.advance(run_id)
        except Exception as e:  # noqa: BLE001 - recorded on the run; the next kick retries from the checkpoint
            self.harness.m.ledger.event(run_id, "harness_error", payload={"error": f"{type(e).__name__}: {str(e)[:500]}"})

    def _loop(self) -> None:
        while True:
            run_id = self._q.get()
            self._advance(run_id)
            # Jobs may still be running: keep advancing while the run waits only on a job the watcher will finish.
            st = self.harness.status(run_id)
            if any(t["waiting_for"] == "job" for t in st["threads"]) and st["status"] not in RUN_TERMINAL:
                time.sleep(2 if self.harness.inline_watcher else 10)
                self._q.put(run_id)


def default_harness(mgr: RunManager):
    """Build the harness when the agent workflow is enabled. A Claude transport exists only when paid calls are enabled
    in the process environment; otherwise model calls are refused (BLOCKED_LIVE)."""
    if not mgr.s.agent_phase_enabled:
        return None
    from .harness import Harness
    from .model_gateway import AnthropicTransport
    transport = None
    if mgr.s.paid_calls_enabled:
        try:
            transport = AnthropicTransport(mgr.s)
        except Exception:  # noqa: BLE001 - no credential available: stay blocked rather than fail to start
            transport = None
    return Harness(mgr, transport)


def create_app(manager: RunManager | None = None, *, reconcile: bool = True, harness=None, dispatch: str = "thread") -> FastAPI:
    mgr = manager or default_manager()
    harness = harness if harness is not None else default_harness(mgr)
    dispatcher = Dispatcher(harness, dispatch)
    app = FastAPI(title="Data Engineering Automation for Databricks", version=__version__)
    app.add_middleware(CORSMiddleware, allow_origins=local_origins(), allow_methods=["*"], allow_headers=["*", "Last-Event-ID"])
    app.state.manager = mgr
    app.state.reconciled = mgr.reconcile_on_startup() if reconcile else []
    app.state.harness = harness
    app.state.dispatcher = dispatcher
    if harness is not None and reconcile:
        for r in mgr.ledger.all("SELECT DISTINCT run_id FROM graph_threads"):
            if mgr.run(r["run_id"])["status"] not in RUN_TERMINAL:
                dispatcher.kick(r["run_id"])
    created: collections.deque[float] = collections.deque()

    @app.middleware("http")
    async def deny_eval_paths(request: Request, call_next):
        target = unquote(unquote(request.url.path + "?" + request.url.query))
        if EVAL_PATH.search(target) or "/../" in target or target.endswith("/.."):
            return JSONResponse({"detail": {"code": "eval_path_denied", "message": "eval/ and parent paths are never served"}}, 403)
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, exc: RequestValidationError):
        msg = "; ".join(f"{'.'.join(str(x) for x in e['loc'][1:])}: {e['msg']}" for e in exc.errors())
        return JSONResponse({"detail": {"code": "validation", "message": msg or "invalid request"}}, 422)

    def guard(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except RunError as e:
            raise error(STATUS_FOR.get(e.code, 409), e.code, str(e)) from e
        except (SubmissionRefused, TransitionError, IngestionCapReached) as e:
            raise error(409, "invalid_state", str(e)) from e
        except PermissionDenied as e:
            raise error(403, "permission_denied", f"permission denied: {e}") from e
        except LiveDisabled as e:
            raise error(503, "adapter_unavailable", str(e)) from e
        except IntegrityError as e:
            raise error(500, "evidence_corrupt", str(e)) from e
        except KeyError as e:
            raise error(404, "not_found", f"not found: {e}") from e

    def agent_phase_only():
        if not mgr.s.agent_phase_enabled:
            raise error(501, "NOT_IMPLEMENTED_AGENT_PHASE",
                        "notebook generation, jobs and step-wise harness calls run only when the agent workflow is enabled; use POST /api/runs/{run_id}/start")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "app": "databricks-automation", "version": __version__,
                "databricks": "fake (synthetic)" if mgr.synthetic else "live"}

    @app.get("/api/readiness")
    def readiness():
        """Offline configuration readiness. Secret values are never returned; live checks report UNVERIFIED."""
        from .readiness import run_checks, summary
        checks = run_checks(settings=mgr.s)
        return {"checks": [asdict(c) for c in checks], "summary": summary(checks)}

    @app.get("/api/config")
    def config():
        return {"catalog": mgr.s.catalog, "workspace_root": mgr.s.workspace_root, "caps": {k: str(v) for k, v in vars(mgr.s.caps).items()},
                "identities": {"orchestrator": mgr.s.orchestrator_id, "development": mgr.s.development_id, "qa": mgr.s.qa_id},
                "databricks_mode": "fake" if mgr.synthetic else "live", "compute_profile": mgr.s.compute_profile,
                "approval_ttl_hours": mgr.s.approval_ttl_hours, "live_execution": mgr.live_modes(),
                "limits": {"max_upload_bytes_per_file": mgr.s.max_upload_bytes_per_file, "max_upload_bytes_total": mgr.s.max_upload_bytes_total,
                           "max_upload_files": mgr.s.max_upload_files}}

    @app.get("/api/adapter-status")
    def adapter_status():
        return mgr.adapter_status()

    @app.post("/api/runs")
    async def create_run(instruction: str = Form(..., min_length=1, max_length=4000), workbook: UploadFile = File(...),
                         files: list[UploadFile] = File(default=[])):
        t = time.monotonic()
        while created and t - created[0] > 60:
            created.popleft()
        if len(created) >= mgr.s.max_runs_per_minute:
            raise error(429, "rate_limited", f"at most {mgr.s.max_runs_per_minute} runs a minute; wait and try again")
        wb_name = safe_upload_name(workbook.filename)
        if not wb_name.lower().endswith(".xlsx"):
            raise error(400, "invalid_upload", "the DOMD must be an .xlsx workbook")
        if len(files) > mgr.s.max_upload_files:
            raise error(413, "upload_too_large", f"at most {mgr.s.max_upload_files} source files")
        csvs: dict[str, bytes] = {}
        for f in files:
            name = safe_upload_name(f.filename)
            if not name.lower().endswith(".csv"):
                raise error(400, "invalid_upload", f"{name}: only CSV source files are supported")
            if name in csvs:
                raise error(400, "invalid_upload", f"{name} was uploaded twice")
            csvs[name] = await read_limited(f, mgr.s.max_upload_bytes_per_file)
        wb = await read_limited(workbook, mgr.s.max_upload_bytes_per_file)
        if len(wb) + sum(map(len, csvs.values())) > mgr.s.max_upload_bytes_total:
            raise error(413, "upload_too_large", f"uploads total more than {mgr.s.max_upload_bytes_total // (1024 * 1024)} MB")
        created.append(t)
        run_id, report = guard(mgr.create_run, instruction=instruction, workbook_name=wb_name, workbook=wb, files=csvs)
        import hashlib
        uploads = [{"file": n, "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in [(wb_name, wb), *csvs.items()]]
        return {"run_id": run_id, "intake": report.to_dict(), "run": mgr.summary(run_id), "uploads": uploads,
                "cost": {"model_calls": 0, "databricks": "none"}}

    @app.get("/api/runs")
    def list_runs():
        return [mgr.summary(r["run_id"]) for r in mgr.ledger.all("SELECT run_id FROM runs ORDER BY created_at DESC")]

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return guard(mgr.summary, run_id)

    @app.get("/api/runs/{run_id}/intake")
    def get_intake(run_id: str):
        return guard(mgr.intake, run_id)

    @app.post("/api/runs/{run_id}/confirm-objects")
    def confirm(run_id: str, body: ConfirmObjects):
        return guard(mgr.confirm_objects, run_id, body.object_ids, body.confirmed_by)

    @app.post("/api/runs/{run_id}/approve")
    def approve(run_id: str, body: ApproveBody):
        env = guard(mgr.approve, run_id, Approval(**body.model_dump()))
        if harness is not None and mgr.ledger.one("SELECT 1 AS x FROM graph_threads WHERE run_id = ?", (run_id,)):
            dispatcher.kick(run_id)  # a re-approval resumes the waiting authorize step
        return env

    @app.post("/api/runs/{run_id}/start")
    def start(run_id: str):
        out = guard(mgr.start, run_id)
        if harness is not None and out["status"] == "running":
            harness.begin(run_id)
            dispatcher.kick(run_id)
        return out

    @app.get("/api/runs/{run_id}/graph")
    def graph(run_id: str):
        guard(mgr.run, run_id)
        if harness is None:
            raise error(501, "NOT_IMPLEMENTED_AGENT_PHASE", "the agent workflow is not enabled")
        return harness.status(run_id)

    @app.post("/api/runs/{run_id}/provision")
    def provision(run_id: str):
        agent_phase_only()
        return guard(mgr.provision, run_id)

    @app.post("/api/runs/{run_id}/ingest")
    def ingest(run_id: str):
        agent_phase_only()
        res = guard(mgr.ingest, run_id)
        return asdict(res)

    @app.post("/api/runs/{run_id}/objects/{object_id}/notebooks")
    def add_notebook(run_id: str, object_id: str, body: NotebookBody):
        agent_phase_only()
        art, scan = guard(mgr.add_notebook, run_id, object_id, body.kind, body.source, body.produced_by, body.parent_id)
        return {"artifact": art, "scan": {"verdict": scan.verdict, "findings": [vars(f) for f in scan.findings]}}

    @app.post("/api/runs/{run_id}/objects/{object_id}/run")
    def run_notebook(run_id: str, object_id: str, body: RunNotebookBody):
        agent_phase_only()
        return guard(mgr.run_notebook, run_id, object_id, body.kind, body.artifact_id, wait_seconds=min(body.wait_seconds, 30))

    @app.get("/api/runs/{run_id}/objects/{object_id}/contract")
    def contract(run_id: str, object_id: str):
        c, art = guard(mgr.object_contract, run_id, object_id)
        return {"contract": c, "artifact_id": art["artifact_id"], "sha256": art["sha256"]}

    @app.get("/api/runs/{run_id}/objects/{object_id}/clarifications")
    def clarifications(run_id: str, object_id: str):
        guard(mgr.obj, run_id, object_id)
        return [{"clarification_id": a["artifact_id"], **json.loads(mgr.store.read(a["artifact_id"]))}
                for a in mgr.store.list(run_id, object_id, "clarification")]

    @app.post("/api/runs/{run_id}/objects/{object_id}/clarifications/{clarification_id}/answer")
    def answer(run_id: str, object_id: str, clarification_id: str, body: ClarificationAnswer):
        out = guard(mgr.answer_clarification, run_id, object_id, clarification_id, body.answer, body.by)
        dispatcher.kick(run_id)
        return out

    @app.post("/api/runs/{run_id}/objects/{object_id}/decision")
    def decision(run_id: str, object_id: str, body: DecisionBody):
        out = guard(mgr.human_decision, run_id, object_id, body.decision, body.by, body.notes)
        dispatcher.kick(run_id)
        return out

    @app.post("/api/runs/{run_id}/test-events")
    def test_event(run_id: str, body: TestEventBody):
        return guard(mgr.test_event, run_id, body.kind, object_id=body.object_id, question=body.question, rule_refs=body.rule_refs,
                     object_ids=body.object_ids)

    @app.get("/api/tools")
    def tool_catalog():
        from .tools import CATALOG, NOT_MODEL_TOOLS
        return {"tools": [{"name": t.name, "priority": t.priority.value, "side_effect": t.side_effect.value, "roles": list(t.roles),
                           "timeout_seconds": t.timeout_seconds, **t.schema()} for t in CATALOG],
                "not_model_tools": NOT_MODEL_TOOLS}

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str):
        out = guard(mgr.cancel, run_id)
        dispatcher.kick(run_id)
        return out

    @app.post("/api/runs/{run_id}/cancel/confirm")
    def confirm_cancel(run_id: str):
        if guard(mgr.run, run_id)["status"] != "cancellation_pending":
            return {"status": mgr.run(run_id)["status"], "unconfirmed": [], "confirmed": mgr.run(run_id)["status"] == "cancelled"}
        return guard(mgr.confirm_cancellation, run_id)

    @app.post("/api/runs/{run_id}/objects/{object_id}/signoff")
    def signoff(run_id: str, object_id: str, body: SignoffBody):
        return guard(mgr.signoff, run_id, object_id, body.decision, body.by, body.notes)

    @app.get("/api/runs/{run_id}/history")
    def history(run_id: str):
        return guard(mgr.history, run_id)

    @app.get("/api/runs/{run_id}/artifacts")
    def artifacts(run_id: str):
        guard(mgr.run, run_id)
        return [{k: v for k, v in a.items() if k != "path"} for a in mgr.store.list(run_id)]

    def artifact_response(artifact_id: str, run_id: str | None = None) -> Response:
        art = guard(mgr.store.get, artifact_id)
        if run_id is not None and art["run_id"] != run_id:
            raise error(404, "not_found", f"{artifact_id} does not belong to run {run_id}")
        data = guard(mgr.store.read, artifact_id)
        media = "application/json" if art["artifact_type"] in {"intake_report", "qa_input_manifest", "qa_evidence", "object_contract", "clarification"} else "text/plain"
        return Response(data, media_type=media, headers={"X-Content-SHA256": art["sha256"]})

    @app.get("/api/artifacts/{artifact_id}")
    def artifact_content(artifact_id: str):
        return artifact_response(artifact_id)

    @app.get("/api/runs/{run_id}/artifacts/{artifact_id}")
    def run_artifact_content(run_id: str, artifact_id: str):
        guard(mgr.run, run_id)
        return artifact_response(artifact_id, run_id)

    @app.get("/api/runs/{run_id}/jobs")
    def jobs(run_id: str):
        guard(mgr.run, run_id)
        rows = mgr.ledger.all("SELECT * FROM jobs WHERE run_id = ? ORDER BY submitted_at", (run_id,))
        return [{**j, "provenance": mgr.adapter_provenance} for j in rows]

    @app.get("/api/runs/{run_id}/evidence")
    def evidence(run_id: str):
        return guard(mgr.evidence_detail, run_id)

    @app.get("/api/runs/{run_id}/model-calls")
    def model_calls(run_id: str):
        guard(mgr.run, run_id)
        return mgr.ledger.all("SELECT * FROM model_calls WHERE run_id = ? ORDER BY id", (run_id,))

    @app.get("/api/runs/{run_id}/events")
    def events(run_id: str, after: int = 0, limit: int = 1000):
        guard(mgr.run, run_id)
        return mgr.ledger.events_since(run_id, after, limit=min(max(limit, 1), 1000))

    @app.get("/api/runs/{run_id}/stream")
    async def stream(run_id: str, request: Request, after: int = 0, last_event_id: str | None = Header(default=None)):
        """Server-Sent Events over the persisted event log. Resumes after `Last-Event-ID` (or `after`), replays in
        seq order in bounded batches, sends a heartbeat comment while idle, and ends once a terminal run is drained."""
        guard(mgr.run, run_id)
        start = after
        if last_event_id and last_event_id.isdigit():
            start = max(start, int(last_event_id))
        poll, heartbeat, batch_size = 0.25, 15.0, 200

        async def gen():
            last, idle = start, 0.0
            yield "retry: 2000\n\n"
            first = mgr.ledger.one("SELECT MIN(seq) AS s FROM events WHERE run_id = ?", (run_id,))["s"]
            if start and first and start < first - 1:
                yield f"event: reset\ndata: {json.dumps({'reason': 'older events were pruned; reload the run', 'first_seq': first})}\n\n"
            while True:
                if await request.is_disconnected():
                    return
                batch = mgr.ledger.events_since(run_id, last, limit=batch_size)
                for e in batch:
                    last = e["seq"]
                    yield f"id: {e['seq']}\nevent: run_event\ndata: {json.dumps(e, default=str)}\n\n"
                if len(batch) == batch_size:
                    await asyncio.sleep(0)
                    continue
                if not batch and mgr.run(run_id)["status"] in RUN_TERMINAL:
                    yield f"event: end\ndata: {json.dumps({'status': mgr.run(run_id)['status'], 'last_seq': last})}\n\n"
                    return
                idle = 0.0 if batch else idle + poll
                if idle >= heartbeat:
                    idle = 0.0
                    yield ": heartbeat\n\n"
                await asyncio.sleep(poll)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def serve_app() -> FastAPI:
    """Entry point for local serving: loads the root .env (creating it from .env.example only if missing), then builds
    the app. `uvicorn dbxauto.api:serve_app --factory` and `python -m dbxauto` both use it. Tests call create_app()."""
    from .envfile import bootstrap

    bootstrap(echo=lambda line: print(f"[config] {line}", flush=True))
    try:
        return create_app()
    except LiveDisabled as e:
        print(f"[config] ERROR: DBX_LIVE_ENABLED is true but live access cannot start: {e}", flush=True)
        print("[config] Fix the setting above, or set DBX_LIVE_ENABLED=false to use the fake workspace.", flush=True)
        raise SystemExit(2) from None


app = None  # created by `python -m dbxauto` or `uvicorn dbxauto.api:serve_app --factory`
