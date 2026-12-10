"""FastAPI application: agentic entry points for the UI plus business endpoints.

Local single-user POC: bind to 127.0.0.1 only; CORS allows the local UI origin only.
"""
from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings
from .databricks.client import PermissionDenied
from .databricks.fake import FakeDatabricks
from .ingestion import IngestionCapReached
from .jobs import SubmissionRefused
from .runs import Approval, RunError, RunManager
from .states import TransitionError

LOCAL_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]


class ConfirmObjects(BaseModel):
    object_ids: list[str]
    confirmed_by: str = "local-user"


class ApproveBody(BaseModel):
    approved_by: str = "local-user"
    acknowledge_caps: bool = True
    allow_dev_slice: bool = False
    allow_expanded_scope: bool = False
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


class SignoffBody(BaseModel):
    decision: str = Field(pattern="^(pending|accepted|rejected)$")
    by: str = "local-user"
    notes: str = ""


def default_manager(settings: Settings | None = None) -> RunManager:
    settings = settings or Settings()
    fake = FakeDatabricks()
    fake.grant_catalog(settings.orchestrator_id, "USE CATALOG", "CREATE SCHEMA")
    for p in (settings.development_id, settings.qa_id):
        fake.grant_catalog(p, "USE CATALOG")
    fake.allow_run_as(settings.orchestrator_id, settings.development_id, settings.qa_id)
    return RunManager(settings, fake)


def create_app(manager: RunManager | None = None) -> FastAPI:
    mgr = manager or default_manager()
    app = FastAPI(title="Databricks Automation", version=__version__)
    app.add_middleware(CORSMiddleware, allow_origins=LOCAL_ORIGINS, allow_methods=["*"], allow_headers=["*"])
    app.state.manager = mgr

    def guard(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except (RunError, SubmissionRefused, TransitionError, IngestionCapReached) as e:
            raise HTTPException(409, str(e)) from e
        except PermissionDenied as e:
            raise HTTPException(403, f"permission denied: {e}") from e
        except KeyError as e:
            raise HTTPException(404, f"not found: {e}") from e

    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": __version__, "databricks": "fake (synthetic)" if mgr.synthetic else "live"}

    @app.get("/api/config")
    def config():
        return {"catalog": mgr.s.catalog, "caps": {k: str(v) for k, v in vars(mgr.s.caps).items()},
                "identities": {"orchestrator": mgr.s.orchestrator_id, "development": mgr.s.development_id, "qa": mgr.s.qa_id},
                "databricks_mode": "fake" if mgr.synthetic else "live"}

    @app.post("/api/runs")
    async def create_run(instruction: str = Form(...), workbook: UploadFile = File(...), files: list[UploadFile] = File(default=[])):
        if not (workbook.filename or "").lower().endswith(".xlsx"):
            raise HTTPException(400, "the DOMD must be an .xlsx workbook")
        csvs = {}
        for f in files:
            if not (f.filename or "").lower().endswith(".csv"):
                raise HTTPException(400, f"{f.filename}: only CSV source files are supported")
            csvs[os.path.basename(f.filename)] = await f.read()
        run_id, report = guard(mgr.create_run, instruction=instruction, workbook_name=os.path.basename(workbook.filename),
                               workbook=await workbook.read(), files=csvs)
        return {"run_id": run_id, "intake": report.to_dict(), "run": mgr.summary(run_id)}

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
        return guard(mgr.approve, run_id, Approval(**body.model_dump()))

    @app.post("/api/runs/{run_id}/provision")
    def provision(run_id: str):
        return guard(mgr.provision, run_id)

    @app.post("/api/runs/{run_id}/ingest")
    def ingest(run_id: str):
        res = guard(mgr.ingest, run_id)
        return asdict(res)

    @app.post("/api/runs/{run_id}/objects/{object_id}/notebooks")
    def add_notebook(run_id: str, object_id: str, body: NotebookBody):
        art, scan = guard(mgr.add_notebook, run_id, object_id, body.kind, body.source, body.produced_by, body.parent_id)
        return {"artifact": art, "scan": {"verdict": scan.verdict, "findings": [vars(f) for f in scan.findings]}}

    @app.post("/api/runs/{run_id}/objects/{object_id}/run")
    def run_notebook(run_id: str, object_id: str, body: RunNotebookBody):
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
        return guard(mgr.answer_clarification, run_id, object_id, clarification_id, body.answer, body.by)

    @app.get("/api/tools")
    def tool_catalog():
        from .tools import CATALOG, NOT_MODEL_TOOLS
        return {"tools": [{"name": t.name, "priority": t.priority.value, "side_effect": t.side_effect.value, "roles": list(t.roles),
                           "timeout_seconds": t.timeout_seconds, **t.schema()} for t in CATALOG],
                "not_model_tools": NOT_MODEL_TOOLS}

    @app.post("/api/runs/{run_id}/cancel")
    def cancel(run_id: str):
        return guard(mgr.cancel, run_id)

    @app.post("/api/runs/{run_id}/objects/{object_id}/signoff")
    def signoff(run_id: str, object_id: str, body: SignoffBody):
        return guard(mgr.signoff, run_id, object_id, body.decision, body.by, body.notes)

    @app.get("/api/runs/{run_id}/artifacts")
    def artifacts(run_id: str):
        guard(mgr.run, run_id)
        return [{k: v for k, v in a.items() if k != "path"} for a in mgr.store.list(run_id)]

    @app.get("/api/artifacts/{artifact_id}")
    def artifact_content(artifact_id: str):
        data = guard(mgr.store.read, artifact_id)
        art = mgr.store.get(artifact_id)
        media = "application/json" if art["artifact_type"] in {"intake_report", "qa_input_manifest", "qa_evidence"} else "text/plain"
        return Response(data, media_type=media)

    @app.get("/api/runs/{run_id}/jobs")
    def jobs(run_id: str):
        return mgr.ledger.all("SELECT * FROM jobs WHERE run_id = ? ORDER BY submitted_at", (run_id,))

    @app.get("/api/runs/{run_id}/evidence")
    def evidence(run_id: str):
        return mgr.ledger.all("SELECT * FROM qa_evidence WHERE run_id = ? ORDER BY id", (run_id,))

    @app.get("/api/runs/{run_id}/events")
    def events(run_id: str, after: int = 0):
        guard(mgr.run, run_id)
        return mgr.ledger.events_since(run_id, after)

    @app.get("/api/runs/{run_id}/stream")
    async def stream(run_id: str, request: Request, after: int = 0):
        guard(mgr.run, run_id)

        async def gen():
            last = after
            while not await request.is_disconnected():
                for e in mgr.ledger.events_since(run_id, last):
                    last = e["seq"]
                    yield f"id: {e['seq']}\nevent: {e['kind']}\ndata: {json.dumps(e, default=str)}\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


app = None  # created by `python -m dbxauto` or `uvicorn dbxauto.api:create_app --factory`
