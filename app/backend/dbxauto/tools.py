"""The typed tool surface that model roles may call.

Each tool has a specific name, a JSON schema generated from its input model, a short description, an
explicit side-effect label, the roles allowed to call it, a timeout and structured failures. The run and
role are bound by the harness, never taken from model arguments, so a tool can only act on its own run.
Every call goes through the run manager, which still enforces approvals, caps and state rules.

The full inventory, including the operations deliberately kept out of the model's reach, is in
docs/tools/tool-inventory.md.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .databricks.client import PermissionDenied
from .ingestion import IngestionCapReached
from .jobs import CapReached, SubmissionRefused
from .knowledge import KnowledgeBase
from .runs import RunError, RunManager
from .states import TransitionError

ROLES = ("planning", "development", "qa", "development_repair", "qa_repair", "reporting")
ERROR_TRACE_CHARS = 4000
OBJECT_ID = r"^[A-Za-z0-9_\-]{1,32}$"


class SideEffect(str, Enum):
    READ_ONLY = "read_only"              # reads ledger, artifacts or the knowledge base
    LOCAL_WRITE = "local_write"          # writes an immutable artifact or ledger record; nothing leaves the machine
    WORKFLOW_STATE = "workflow_state"    # changes run or object state and may pause the run for a person
    CHARGEABLE = "chargeable"            # starts Databricks compute; counted against the job cap


class Priority(str, Enum):
    P1 = "P1"
    P2 = "P2"
    P3 = "P3"


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------- inputs
class GetObjectContract(_In):
    object_id: str = Field(pattern=OBJECT_ID, description="Object ID from the approved scope, for example O01.")


class GetBronzeSchema(_In):
    tables: list[str] | None = Field(default=None, max_length=20, description="Bronze table names (short names). Omit for all tables.")


class SearchKnowledge(_In):
    query: str = Field(min_length=2, max_length=300, description="Keywords, for example 'decimal rounding totals'.")
    category: str | None = Field(default=None, max_length=40, description="Optional knowledge-base category, for example 'data-contracts'.")
    tags: list[str] | None = Field(default=None, max_length=10)
    limit: int = Field(default=5, ge=1, le=10)


class GetKnowledgePage(_In):
    page_id: str = Field(max_length=120, description="Page id from search_knowledge, for example 'transformation-rules.financial-arithmetic'.")


class ReportScope(_In):
    object_ids: list[str] = Field(min_length=1, max_length=20, description="Every object the approved contracts describe.")
    dependencies_changed: bool = Field(default=False, description="True if an object needs a source the approval did not list.")
    notes: str = Field(default="", max_length=1000)


class RequestClarification(_In):
    object_id: str = Field(pattern=OBJECT_ID)
    question: str = Field(min_length=10, max_length=2000, description="One specific question a person can answer.")
    rule_refs: list[str] = Field(default_factory=list, max_length=20, description="DOMD rule IDs or sheet/row references.")


class SaveNotebook(_In):
    object_id: str = Field(pattern=OBJECT_ID)
    source: str = Field(min_length=1, max_length=200_000, description="Complete Databricks notebook source (Python, '# COMMAND ----------' cells).")
    parent_artifact_id: str | None = Field(default=None, description="The revision this one repairs, if any.")
    change_summary: str = Field(default="", max_length=2000)


class RunNotebook(_In):
    object_id: str = Field(pattern=OBJECT_ID)
    artifact_id: str = Field(description="An approved notebook revision from save_notebook.")


class GetJobResult(_In):
    submission_id: str = Field(max_length=64)


class GetNotebook(_In):
    artifact_id: str = Field(max_length=200)


class GetQaEvidence(_In):
    object_id: str = Field(pattern=OBJECT_ID)


class GetRunSummary(_In):
    pass


# ---------------------------------------------------------------------------- results
@dataclass
class ToolError:
    code: str  # not_allowed | invalid_input | not_found | refused | permission_denied | cap_reached | timeout | internal
    message: str
    retryable: bool = False


@dataclass
class ToolResult:
    tool: str
    ok: bool
    data: Any = None
    error: ToolError | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict:
        out = {"tool": self.tool, "ok": self.ok, "duration_ms": self.duration_ms}
        if self.ok:
            out["data"] = self.data
        else:
            out["error"] = vars(self.error)
        return out


@dataclass(frozen=True)
class ToolSpec:
    name: str
    priority: Priority
    description: str
    input_model: type[BaseModel]
    side_effect: SideEffect
    roles: tuple[str, ...]
    timeout_seconds: int
    notebook_kind: Literal["development", "qa"] | None = None  # set when the role decides the kind

    def schema(self) -> dict:
        s = _strict_compatible(self.input_model.model_json_schema())
        s.pop("title", None)
        return {"name": self.name, "description": self.description, "input_schema": s}


# Strict tool use accepts only a subset of JSON Schema: no numeric bounds, no string length limits and
# no array length limits beyond minItems 0 or 1. The input models still enforce every limit when a tool
# call is validated, so dropping these keywords from the schema sent to the model loosens nothing.
_UNSUPPORTED_STRICT_KEYS = frozenset({"maxItems", "minLength", "maxLength", "minimum", "maximum",
                                      "exclusiveMinimum", "exclusiveMaximum", "multipleOf"})


def _strict_compatible(node: Any) -> Any:
    if isinstance(node, list):
        return [_strict_compatible(v) for v in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in _UNSUPPORTED_STRICT_KEYS:
            continue
        if key == "minItems" and isinstance(value, int) and value > 1:
            continue
        # "properties" and "$defs" map names to sub-schemas, so their keys are never schema keywords.
        if key in ("properties", "$defs") and isinstance(value, dict):
            out[key] = {k: _strict_compatible(v) for k, v in value.items()}
        else:
            out[key] = _strict_compatible(value)
    return out


DEV_ROLES = ("development", "development_repair")
QA_ROLES = ("qa", "qa_repair")
ROLE_KIND = {"development": "development", "development_repair": "development", "qa": "qa", "qa_repair": "qa"}

CATALOG: tuple[ToolSpec, ...] = (
    ToolSpec("get_object_contract", Priority.P1,
             "Return every DOMD row for one approved object (object entry, mappings, rules, joins, scenarios) plus the "
             "source and dictionary rows for the tables it uses, with sheet and row numbers, and answered clarifications. "
             "Read-only. Use this before planning or writing code for the object.",
             GetObjectContract, SideEffect.READ_ONLY, ("planning",) + DEV_ROLES + QA_ROLES, 30),
    ToolSpec("get_bronze_schema", Priority.P1,
             "Return the run's Bronze tables: column names (all raw strings), the original CSV headers, row counts, file hashes "
             "and the audit columns. Read-only; returns no data rows.",
             GetBronzeSchema, SideEffect.READ_ONLY, ("planning",) + DEV_ROLES + QA_ROLES, 15),
    ToolSpec("search_knowledge", Priority.P1,
             "Keyword search of the engineering knowledge base, limited to the pages your role may read. Returns page ids, "
             "titles, authority and a short excerpt. Read-only.",
             SearchKnowledge, SideEffect.READ_ONLY, ROLES, 10),
    ToolSpec("get_knowledge_page", Priority.P1,
             "Return one knowledge-base page in full (up to 12,000 characters) with its hash, if your role may read it. Read-only.",
             GetKnowledgePage, SideEffect.READ_ONLY, ROLES, 10),
    ToolSpec("report_scope", Priority.P1,
             "Report the objects your interpretation of the approved contracts covers. If they differ from the approved list, "
             "or an object needs an unlisted source, the run pauses for the user's re-approval. Changes run state.",
             ReportScope, SideEffect.WORKFLOW_STATE, ("planning",), 10),
    ToolSpec("request_clarification", Priority.P1,
             "Ask the user one question about a missing or contradictory business rule instead of guessing. The object "
             "pauses until a person answers. Use only before code is generated. Changes object state.",
             RequestClarification, SideEffect.WORKFLOW_STATE, ("planning",) + DEV_ROLES + QA_ROLES, 10),
    ToolSpec("save_notebook", Priority.P1,
             "Store a new immutable notebook revision for an object and run the static security scan on it. The notebook "
             "kind is fixed by your role. Returns the artifact id, hash, scan verdict and findings. Nothing runs yet.",
             SaveNotebook, SideEffect.LOCAL_WRITE, DEV_ROLES + QA_ROLES, 30),
    ToolSpec("run_notebook", Priority.P1,
             "Run an approved notebook revision on Databricks under your role's identity (Development or read-only QA). "
             "Counts against the run's job cap. QA runs only after the object's Development job succeeded. Returns a "
             "submission id; use get_job_result to follow it.",
             RunNotebook, SideEffect.CHARGEABLE, DEV_ROLES + QA_ROLES, 60),
    ToolSpec("get_job_result", Priority.P1,
             "Return a job's observed state, result, failure class, the first part of its error trace, and the object's "
             "state after the result was applied. Only for jobs of your notebook kind. Read-only.",
             GetJobResult, SideEffect.READ_ONLY, DEV_ROLES + QA_ROLES + ("reporting",), 30),
    ToolSpec("get_notebook", Priority.P1,
             "Return the source of a notebook revision of your own notebook kind (Development roles cannot read QA "
             "notebooks and QA roles cannot read Development notebooks). Read-only.",
             GetNotebook, SideEffect.READ_ONLY, DEV_ROLES + QA_ROLES, 10),
    ToolSpec("get_qa_evidence", Priority.P1,
             "Return the QA evidence records for an object: outcome, verdict, reason, claimed and actual file hashes and the "
             "exit-value summary. Read-only. Not available to Development roles.",
             GetQaEvidence, SideEffect.READ_ONLY, QA_ROLES + ("reporting",), 15),
    ToolSpec("get_run_summary", Priority.P1,
             "Return the run's status, objects with states and repair use, job count against the cap, and signoff. Read-only.",
             GetRunSummary, SideEffect.READ_ONLY, ("planning", "reporting"), 10),
)
BY_NAME = {t.name: t for t in CATALOG}


class ToolRegistry:
    """Dispatches validated tool calls for one run and one role."""

    def __init__(self, manager: RunManager, kb: KnowledgeBase | None = None, clock: Callable[[], float] = time.monotonic) -> None:
        self.m = manager
        self.kb = kb or KnowledgeBase()
        self.clock = clock

    def specs_for(self, role: str) -> list[ToolSpec]:
        return [t for t in CATALOG if role in t.roles]

    def schemas_for(self, role: str) -> list[dict]:
        return [t.schema() for t in self.specs_for(role)]

    def call(self, *, run_id: str, role: str, tool: str, arguments: dict) -> ToolResult:
        start = self.clock()
        res = self._call(run_id, role, tool, arguments)
        res.duration_ms = int((self.clock() - start) * 1000)
        if res.ok and res.duration_ms > BY_NAME[tool].timeout_seconds * 1000:
            res = ToolResult(tool, False, error=ToolError("timeout", f"{tool} exceeded {BY_NAME[tool].timeout_seconds}s", True),
                             duration_ms=res.duration_ms)
        self.m.ledger.event(run_id, "tool_call", arguments.get("object_id") if isinstance(arguments, dict) else None,
                            {"role": role, "tool": tool, "ok": res.ok, "error": res.error.code if res.error else None,
                             "duration_ms": res.duration_ms}, provenance="local")
        return res

    def _call(self, run_id: str, role: str, tool: str, arguments: dict) -> ToolResult:
        spec = BY_NAME.get(tool)
        if spec is None:
            return ToolResult(tool, False, error=ToolError("not_found", f"unknown tool {tool}"))
        if role not in spec.roles:
            return ToolResult(tool, False, error=ToolError("not_allowed", f"the {role} role may not call {tool}"))
        try:
            args = spec.input_model.model_validate(arguments)
        except ValidationError as e:
            return ToolResult(tool, False, error=ToolError("invalid_input", json.dumps(e.errors(include_url=False, include_context=False), default=str)[:2000]))
        handler = getattr(self, f"_t_{tool}")
        try:
            return ToolResult(tool, True, handler(run_id, role, args))
        except PermissionDenied as e:
            return ToolResult(tool, False, error=ToolError("permission_denied", str(e)))
        except (CapReached, IngestionCapReached) as e:
            return ToolResult(tool, False, error=ToolError("cap_reached", str(e)))
        except (RunError, SubmissionRefused, TransitionError) as e:
            return ToolResult(tool, False, error=ToolError("refused", str(e)))
        except KeyError as e:
            return ToolResult(tool, False, error=ToolError("not_found", str(e).strip("'\"")))
        except Exception as e:  # noqa: BLE001 - returned to the model as a bounded, non-secret message
            return ToolResult(tool, False, error=ToolError("internal", f"{type(e).__name__}: {str(e)[:500]}", True))

    # ------------------------------------------------------------------ handlers
    def _scoped_object(self, run_id: str, object_id: str) -> dict:
        if object_id not in self.m.approved_object_ids(run_id):
            raise RunError(f"{object_id} is not in the run's approved scope")
        return self.m.obj(run_id, object_id)

    def _t_get_object_contract(self, run_id, role, a: GetObjectContract):
        contract, art = self.m.object_contract(run_id, a.object_id)
        return {"contract": contract, "artifact_id": art["artifact_id"], "sha256": art["sha256"]}

    def _t_get_bronze_schema(self, run_id, role, a: GetBronzeSchema):
        return {"tables": self.m.bronze_schema(run_id, a.tables)}

    def _t_search_knowledge(self, run_id, role, a: SearchKnowledge):
        hits = self.kb.search(role, a.query, category=a.category, tags=a.tags, limit=a.limit)
        out = []
        for page, score in hits:
            body = page.text.split("## Purpose and applicability", 1)[-1].strip()
            out.append({"page_id": page.id, "title": page.title, "category": page.category, "authority": page.authority,
                        "tags": page.tags, "score": round(score, 1), "excerpt": body[:400]})
        return {"results": out}

    def _t_get_knowledge_page(self, run_id, role, a: GetKnowledgePage):
        page = self.kb.get(role, a.page_id)
        return {"page_id": page.id, "title": page.title, "authority": page.authority, "sha256": page.sha256,
                "text": page.text[:MAX_PAGE], "truncated": len(page.text) > MAX_PAGE}

    def _t_report_scope(self, run_id, role, a: ReportScope):
        # Recorded only. The harness's reconcile_scope step compares it with the approval before any Databricks work.
        rep = self.m.record_scope_report(run_id, a.object_ids, a.dependencies_changed, a.notes)
        return {"recorded": True, "matches_approval": rep["matches_approval"],
                "note": "the harness compares this list with the approval; a difference pauses the run for re-approval"}

    def _t_request_clarification(self, run_id, role, a: RequestClarification):
        self._scoped_object(run_id, a.object_id)
        return self.m.request_clarification(run_id, a.object_id, a.question, a.rule_refs, asked_by=role)

    def _t_save_notebook(self, run_id, role, a: SaveNotebook):
        kind = ROLE_KIND[role]
        self._scoped_object(run_id, a.object_id)
        if a.parent_artifact_id:
            parent = self.m.store.get(a.parent_artifact_id)
            if parent["artifact_type"] != f"{kind}_notebook" or parent["object_id"] != a.object_id:
                raise RunError("the parent revision must be a notebook of the same kind and object")
        art, scan = self.m.add_notebook(run_id, a.object_id, kind, a.source, produced_by=role, parent_id=a.parent_artifact_id)
        return {"artifact_id": art["artifact_id"], "sha256": art["sha256"], "kind": kind, "scan_verdict": scan.verdict,
                "findings": [vars(f) for f in scan.findings][:50], "object_state": self.m.obj(run_id, a.object_id)["state"]}

    def _t_run_notebook(self, run_id, role, a: RunNotebook):
        kind = ROLE_KIND[role]
        self._scoped_object(run_id, a.object_id)
        art = self.m.store.get(a.artifact_id)
        if art["artifact_type"] != f"{kind}_notebook":
            raise RunError(f"the {role} role may run only {kind} notebooks")
        job = self.m.run_notebook(run_id, a.object_id, kind, a.artifact_id)
        return {"submission_id": job["submission_id"], "state": job["state"], "run_as": job["run_as"],
                "jobs_used": self.m.jobs.jobs_used(run_id), "job_cap": self.m.s.caps.max_notebook_jobs}

    def _t_get_job_result(self, run_id, role, a: GetJobResult):
        job = self.m.ledger.one("SELECT * FROM jobs WHERE submission_id = ? AND run_id = ?", (a.submission_id, run_id))
        if not job:
            raise KeyError(f"job {a.submission_id}")
        if role in ROLE_KIND and job["kind"] != ROLE_KIND[role]:
            raise RunError(f"the {role} role may read only {ROLE_KIND[role]} jobs")
        if job["state"] != "TERMINATED":
            before = job
            job = self.m.jobs.poll(a.submission_id)
            if job["state"] == "TERMINATED" and before["state"] != "TERMINATED":
                self.m.apply_job_result(job)
        err = job["error"] or ""
        return {"submission_id": job["submission_id"], "kind": job["kind"], "state": job["state"], "result_state": job["result_state"],
                "failure_class": job["failure_class"], "error_trace": err[:ERROR_TRACE_CHARS], "error_truncated": len(err) > ERROR_TRACE_CHARS,
                "exit_value": (job["exit_value"] or "")[:4096] or None, "object_state": self.m.obj(run_id, job["object_id"])["state"]}

    def _t_get_notebook(self, run_id, role, a: GetNotebook):
        art = self.m.store.get(a.artifact_id)
        kind = ROLE_KIND[role]
        if art["run_id"] != run_id or art["artifact_type"] != f"{kind}_notebook":
            raise RunError(f"the {role} role may read only {kind} notebooks of this run")
        return {"artifact_id": art["artifact_id"], "sha256": art["sha256"], "object_id": art["object_id"],
                "parent_id": art["parent_id"], "source": self.m.store.read(a.artifact_id).decode("utf-8")}

    def _t_get_qa_evidence(self, run_id, role, a: GetQaEvidence):
        self._scoped_object(run_id, a.object_id)
        rows = self.m.ledger.all("SELECT * FROM qa_evidence WHERE run_id = ? AND object_id = ? ORDER BY id", (run_id, a.object_id))
        return {"records": [{k: r[k] for k in ("submission_id", "qa_revision_sha", "outcome", "verdict", "reason", "claimed_sha256",
                                                "actual_sha256", "at")} | {"summary": json.loads(r["summary_json"] or "null")}
                            for r in rows]}

    def _t_get_run_summary(self, run_id, role, a: GetRunSummary):
        s = self.m.summary(run_id)
        s.pop("approval", None)
        return s


MAX_PAGE = 12_000

# Operations that exist as business or agentic APIs but are deliberately not model tools.
NOT_MODEL_TOOLS: dict[str, str] = {
    "approve_run": "Human authorization; a model can never approve its own budget, scope or privileges.",
    "confirm_objects": "Human confirmation of object IDs when intake cannot resolve them.",
    "answer_clarification": "Answered by a person in the UI.",
    "provision_sandbox": "Deterministic step the run manager performs after approval.",
    "ingest_bronze": "Deterministic step the run manager performs after approval.",
    "cancel_run": "User action from the UI; cancellation must not depend on model judgment.",
    "record_signoff": "Business acceptance is recorded by a person only.",
    "use_repair_round": "The harness opens a repair round from the classified failure; the model cannot grant itself rounds.",
    "execute_sql / run_shell / http_request": "Never offered. Arbitrary SQL, shell and network access are out of scope.",
}
