"""The Claude + LangGraph harness: one controlled workflow with logical roles.

Two checkpointed graphs share one SQLite checkpointer (`checkpoints.sqlite`, separate from the factual ledger):

- the run graph, one thread per run:
  authorize -> plan -> reconcile_scope -> sandbox -> objects -> report
- the object graph, one thread per approved object, so objects progress independently:
  contract -> generate_development -> generate_qa -> submit_development -> observe_development
  -> submit_qa -> observe_qa, with repair_development, repair_qa and human_decision branches.

The ledger is the authority for facts (approvals, objects, jobs, artifacts, spend). Checkpoints only record where
each thread is. A node that must wait (for approval, a job, a clarification or a human decision) records what it
waits for and calls `interrupt`; `Harness.advance` resumes it when the ledger shows the condition is met.

Code, not the model, decides every transition: which role runs, when a job is submitted (generation roles are never
offered `run_notebook`), how a failure is classified and whether a repair round is opened.
"""
from __future__ import annotations

import difflib
import json
import sqlite3
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from .databricks.client import PermissionDenied
from .ingestion import IngestionCapReached
from .jobs import CapReached, SubmissionRefused
from .ledger import now
from .model_gateway import BlockedLive, BudgetExhausted, ModelGateway, ModelTransport
from .prompts import PROMPT_VERSION, ROLE_PROMPTS
from .qa_isolation import QaIsolationViolation, record_manifest
from .runs import RunError, RunManager
from .states import RUN_TERMINAL
from .tools import ToolRegistry
from .watcher import Watcher

QA_ROLES = {"qa", "qa_repair"}
RESULT_CHARS = 20_000
RECURSION_LIMIT = 200


class RunState(TypedDict, total=False):
    run_id: str


class ObjectState(TypedDict, total=False):
    run_id: str
    object_id: str
    dev_artifact: str
    qa_artifact: str
    dev_submission: str
    qa_submission: str
    dev_ok: bool
    repair_reason: str


@dataclass
class RoleOutcome:
    status: str = "done"  # done | saved | clarification | budget | blocked_live | isolation | truncated | refusal | turn_limit | cancelled | stopped | model_error
    reason: str = ""
    artifact_id: str | None = None
    scan_verdict: str | None = None
    summary: str = ""
    scope_reported: bool = False
    turns: int = 0
    tools_called: list[str] = field(default_factory=list)


def classify_failure(m: RunManager, run_id: str, object_id: str, job: dict | None = None) -> str:
    """Deterministic failure class from recorded facts. The model never chooses it."""
    o = m.obj(run_id, object_id)
    if o["state"] == "scan_rejected":
        return "scan_rejection"
    if o["state"] == "budget_exhausted":
        return "budget"
    if o["state"] == "awaiting_human_decision" or o["state"] == "qa_failed":
        return "qa_assertion_failure"
    if job is not None:
        fc = job.get("failure_class")
        if fc in {"infrastructure", "cancelled", "timeout"}:
            return {"infrastructure": "infrastructure", "cancelled": "cancelled", "timeout": "infrastructure"}[fc]
        if job["kind"] == "qa" and fc is None:
            return "qa_evidence_error"
        if fc == "code_exception":
            return "code_exception"
    if o["state"] == "qa_error":
        return "qa_evidence_error"
    return "code_exception" if o["state"] == "dev_failed" else "none"


REPAIRABLE = {"code_exception", "qa_evidence_error", "scan_rejection"}


class Harness:
    def __init__(self, manager: RunManager, transport: ModelTransport | None, *, registry: ToolRegistry | None = None,
                 checkpoint_path: Path | str | None = None, inline_watcher: bool | None = None) -> None:
        self.m = manager
        self.s = manager.s
        self.gateway = ModelGateway(manager, transport)
        self.transport = transport
        self.tools = registry or ToolRegistry(manager)
        self.watcher = Watcher(manager, observer="inline-watcher")
        self.inline_watcher = manager.synthetic if inline_watcher is None else inline_watcher
        manager.model_transport = transport
        path = Path(checkpoint_path or self.s.data_dir / "checkpoints.sqlite")
        path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA busy_timeout = 15000")
        self.saver = SqliteSaver(self._conn)
        self.saver.setup()
        self.run_graph = self._build_run_graph().compile(checkpointer=self.saver)
        self.object_graph = self._build_object_graph().compile(checkpointer=self.saver)
        self._lock = threading.RLock()

    def close(self) -> None:
        self._conn.close()

    # ================================================================== thread registry
    @staticmethod
    def object_thread(run_id: str, object_id: str) -> str:
        return f"{run_id}:{object_id}"

    def _register(self, thread_id: str, run_id: str, object_id: str | None) -> None:
        self.m.ledger.execute("INSERT OR IGNORE INTO graph_threads (thread_id, run_id, object_id, updated_at) VALUES (?,?,?,?)",
                              (thread_id, run_id, object_id, now()))

    def _mark(self, thread_id: str, node: str, waiting_for: str | None = None, ref: str | None = None) -> None:
        self.m.ledger.execute("UPDATE graph_threads SET last_node = ?, waiting_for = ?, waiting_ref = ?, updated_at = ? WHERE thread_id = ?",
                              (node, waiting_for, ref, now(), thread_id))

    def _wait(self, thread_id: str, node: str, waiting_for: str, ref: str | None, run_id: str, object_id: str | None) -> None:
        """Record the wait in the ledger, then pause the thread. Returns only when the thread is resumed."""
        self._mark(thread_id, node, waiting_for, ref)
        self.m.ledger.event(run_id, "graph_waiting", object_id, {"node": node, "waiting_for": waiting_for, "ref": ref})
        interrupt({"waiting_for": waiting_for, "ref": ref, "run_id": run_id, "object_id": object_id})

    def threads(self, run_id: str) -> list[dict]:
        return self.m.ledger.all("SELECT * FROM graph_threads WHERE run_id = ? ORDER BY (object_id IS NOT NULL), object_id", (run_id,))

    # ================================================================== helpers
    def _cancelling(self, run_id: str) -> bool:
        r = self.m.run(run_id)
        return r["stop_reason"] == "cancel_requested" or r["status"] in {"cancellation_pending", "cancelled"}

    def _stopped(self, run_id: str, object_id: str) -> bool:
        r = self.m.run(run_id)
        if r["stop_reason"] == "cancel_requested" or (r["stop_reason"] or "").startswith("cap:"):
            return True
        return bool(self.m.obj(run_id, object_id)["is_terminal"])

    def _halt(self, run_id: str, object_id: str, outcome: RoleOutcome | None = None, *, reason: str = "") -> None:
        """Stop an object truthfully after a failure that no repair can fix."""
        o = self.m.obj(run_id, object_id)
        if o["is_terminal"] or self._cancelling(run_id):
            return
        status = outcome.status if outcome else "blocked"
        why = reason or (outcome.reason if outcome else "")
        if status == "budget":
            self.m.set_object_state(run_id, object_id, "budget_exhausted", f"model budget: {why}"[:300])
        elif status == "cancelled":
            return
        else:
            label = {"blocked_live": "BLOCKED_LIVE", "isolation": "qa_isolation_violation", "truncated": "model output truncated",
                     "refusal": "model refused", "turn_limit": "turn limit reached", "model_error": "model call failed",
                     "stopped": "stopped"}.get(status, status)
            self.m.set_object_state(run_id, object_id, "blocked", f"{label}: {why}"[:300])

    def _store_diff(self, run_id: str, object_id: str, parent_id: str, child_id: str, kind: str) -> dict:
        old = self.m.store.read(parent_id).decode("utf-8").splitlines(keepends=True)
        new = self.m.store.read(child_id).decode("utf-8").splitlines(keepends=True)
        diff = "".join(difflib.unified_diff(old, new, fromfile=parent_id, tofile=child_id))
        sm = difflib.SequenceMatcher(None, old, new)
        kept = sum(b.size for b in sm.get_matching_blocks())
        meta = {"kind": kind, "from": parent_id, "to": child_id, "lines_kept": kept, "lines_before": len(old), "lines_after": len(new)}
        art = self.m.store.put(run_id=run_id, object_id=object_id, artifact_type="diff", produced_by="harness",
                               data=diff.encode("utf-8"), parent_id=child_id, meta=meta)
        self.m.ledger.event(run_id, "repair_diff", object_id, {"artifact_id": art["artifact_id"], **meta})
        return art

    def _contract_art(self, run_id: str, object_id: str) -> dict:
        _, art = self.m.object_contract(run_id, object_id)
        return art

    def _bronze_art(self, run_id: str) -> dict:
        data = json.dumps(self.m.bronze_schema(run_id), indent=2, sort_keys=True).encode()
        for a in self.m.store.list(run_id, artifact_type="bronze_schema"):
            if self.m.store.read(a["artifact_id"]) == data:
                return a
        return self.m.store.put(run_id=run_id, artifact_type="bronze_schema", produced_by="harness", data=data)

    @staticmethod
    def _item(a: dict) -> dict:
        return {"artifact_id": a["artifact_id"], "artifact_type": a["artifact_type"], "sha256": a["sha256"]}

    def _unapplied_job(self, run_id: str, object_id: str, kind: str, artifact_id: str) -> dict | None:
        """A job of this revision whose result has not been applied yet: reused instead of submitting again (restart safety)."""
        return self.m.ledger.one("SELECT * FROM jobs WHERE run_id = ? AND object_id = ? AND kind = ? AND artifact_id = ? AND applied_at IS NULL"
                                 " AND COALESCE(result_state, '') != 'NOT_SUBMITTED' ORDER BY submitted_at DESC LIMIT 1",
                                 (run_id, object_id, kind, artifact_id))

    # ================================================================== role tasks (the only inputs a role receives)
    def planning_task(self, run_id: str) -> str:
        env = self.m.check_approval(run_id)
        return (f"RUN: {run_id}\nApproved objects: {', '.join(env['object_ids'])} (approval v{env['version']}).\n"
                "Read each object's contract and call report_scope once with every object the approved DOMD describes.")

    def development_task(self, run_id: str, object_id: str) -> str:
        art = self._contract_art(run_id, object_id)
        tables = [t["table"].rsplit(".", 1)[-1] for t in self.m.bronze_schema(run_id)]
        return (f"OBJECT: {object_id}\nRUN: {run_id}\nContract: {art['artifact_id']} (sha256 {art['sha256'][:16]}).\n"
                f"Bronze tables: {', '.join(tables)}.\n"
                f"Write the Development notebook for {object_id}: read the contract with get_object_contract, then call save_notebook.")

    def qa_envelope(self, run_id: str, object_id: str) -> tuple[str, list[dict]]:
        """The QA-only input envelope: approved contract, Bronze schema and answered clarifications. Nothing from Development."""
        c_art = self._contract_art(run_id, object_id)
        b_art = self._bronze_art(run_id)
        items = [self._item(c_art), self._item(b_art)]
        items += [self._item(a) for a in self.m.store.list(run_id, object_id, "clarification")
                  if json.loads(self.m.store.read(a["artifact_id"])).get("answer")]
        text = (f"OBJECT: {object_id}\nRUN: {run_id}\n"
                f"Approved contract ({c_art['artifact_id']}):\n{self.m.store.read(c_art['artifact_id']).decode()}\n\n"
                f"Bronze schema ({b_art['artifact_id']}):\n{self.m.store.read(b_art['artifact_id']).decode()}\n")
        return text, items

    def qa_task(self, run_id: str, object_id: str) -> tuple[str, list[dict]]:
        envelope, items = self.qa_envelope(run_id, object_id)
        return envelope + f"\nWrite the independent QA notebook for {object_id} and call save_notebook.", items

    def development_repair_task(self, run_id: str, object_id: str, artifact_id: str, reason: str) -> str:
        """Development code, its error or scan findings, and the contract. Never QA code or QA expected values."""
        src = self.m.store.read(artifact_id).decode()
        parts = [f"OBJECT: {object_id}\nRUN: {run_id}\nRepair the Development notebook {artifact_id}. Change as little as possible.",
                 f"Contract: {self._contract_art(run_id, object_id)['artifact_id']} (read it with get_object_contract)."]
        if reason == "scan":
            scan = self.m.ledger.one("SELECT findings_json FROM scans WHERE artifact_id = ? ORDER BY id DESC LIMIT 1", (artifact_id,))
            parts.append(f"Static scan findings:\n{scan['findings_json'] if scan else '[]'}")
        elif reason == "human":
            d = self.m.ledger.one("SELECT * FROM human_decisions WHERE run_id = ? AND object_id = ? ORDER BY id DESC LIMIT 1", (run_id, object_id))
            ev = self.m.ledger.one("SELECT assertions_json FROM qa_evidence WHERE run_id = ? AND object_id = ? ORDER BY id DESC LIMIT 1",
                                   (run_id, object_id))
            failed = [{"rule_ref": a.get("rule_ref"), "description": a.get("description")}
                      for a in json.loads((ev or {}).get("assertions_json") or "[]") if a.get("status") == "fail"]
            parts.append(f"A person authorized a Development change after a QA finding.\nDecision by {d['by']}: {d['notes'] or '(no notes)'}\n"
                         f"Rules the finding refers to: {json.dumps(failed)}\nChange the logic to meet the contract for these rules.")
        else:
            job = self.m.ledger.one("SELECT * FROM jobs WHERE run_id = ? AND object_id = ? AND kind = 'development' AND artifact_id = ?"
                                    " ORDER BY submitted_at DESC LIMIT 1", (run_id, object_id, artifact_id))
            parts.append(f"Job {job['submission_id']} failed ({job['failure_class']}):\n{(job['error'] or '')[:4000]}")
        parts.append(f"Current source ({artifact_id}):\n{src}")
        return "\n\n".join(parts)

    def qa_repair_task(self, run_id: str, object_id: str, artifact_id: str, reason: str) -> tuple[str, list[dict]]:
        """QA code, its error and the QA envelope. Never Development code."""
        envelope, items = self.qa_envelope(run_id, object_id)
        if reason == "scan":
            scan = self.m.ledger.one("SELECT findings_json FROM scans WHERE artifact_id = ? ORDER BY id DESC LIMIT 1", (artifact_id,))
            err = f"Static scan findings:\n{scan['findings_json'] if scan else '[]'}"
        else:
            job = self.m.ledger.one("SELECT * FROM jobs WHERE run_id = ? AND object_id = ? AND kind = 'qa' AND artifact_id = ?"
                                    " ORDER BY submitted_at DESC LIMIT 1", (run_id, object_id, artifact_id))
            ev = self.m.ledger.one("SELECT reason FROM qa_evidence WHERE run_id = ? AND object_id = ? AND submission_id = ?",
                                   (run_id, object_id, job["submission_id"]))
            err = f"QA job {job['submission_id']} result: {job['failure_class'] or 'finished'}; " \
                  f"{(ev or {}).get('reason') or ''}\n{(job['error'] or '')[:4000]}"
        ctx = self.m.store.put(run_id=run_id, object_id=object_id, artifact_type="repair_context", produced_by="harness",
                               data=err.encode(), meta={"kind": "qa", "for": artifact_id})
        qa_art = self.m.store.get(artifact_id)
        items += [self._item(qa_art), self._item(ctx)]
        text = (f"{envelope}\nRepair the QA notebook {artifact_id} without weakening any assertion.\n\n{err}\n\n"
                f"Current QA source ({artifact_id}):\n{self.m.store.read(artifact_id).decode()}")
        return text, items

    # ================================================================== the bounded tool loop
    def run_role(self, run_id: str, role: str, object_id: str | None, task: str, *, parent: str | None = None,
                 qa_items: list[dict] | None = None) -> RoleOutcome:
        system = ROLE_PROMPTS[role]
        tools = [t for t in self.tools.schemas_for(role) if t["name"] != "run_notebook"]  # submission is deterministic
        offered = {t["name"] for t in tools}
        messages: list[dict] = [{"role": "user", "content": task}]
        out = RoleOutcome()
        self.m.ledger.event(run_id, "role_started", object_id, {"role": role, "prompt_version": PROMPT_VERSION, "tools": sorted(offered)})
        for turn in range(self.s.max_turns_per_node):
            out.turns = turn + 1
            if self._cancelling(run_id):
                out.status = "cancelled"
                return out
            manifest_id = None
            if role in QA_ROLES:
                try:
                    man = record_manifest(self.m, run_id, object_id, f"{role}:turn{turn + 1}", qa_items or [],
                                          {"system": system, "messages": messages, "tools": tools})
                except QaIsolationViolation as e:
                    out.status, out.reason = "isolation", str(e)
                    return out
                manifest_id = man["manifest_id"]
            try:
                resp = self.gateway.call(run_id=run_id, role=role, object_id=object_id, system=system, messages=messages,
                                         tools=tools, purpose=f"{role}:{object_id or 'run'}:turn{turn + 1}", manifest_id=manifest_id)
            except BudgetExhausted as e:
                out.status, out.reason = "budget", str(e)
                return out
            except BlockedLive as e:
                out.status, out.reason = "blocked_live", str(e)
                return out
            except RunError as e:
                out.status, out.reason = "stopped", str(e)
                return out
            except Exception as e:  # noqa: BLE001 - provider error after bounded SDK retries
                out.status, out.reason = "model_error", f"{type(e).__name__}: {str(e)[:300]}"
                return out
            text = " ".join(b.text for b in resp.content if b.type == "text").strip()
            if text:
                out.summary = text[:1000]
                self.m.ledger.execute("UPDATE model_calls SET summary = ? WHERE id = (SELECT MAX(id) FROM model_calls WHERE run_id = ?)",
                                      (text[:500], run_id))
            if resp.stop_reason == "max_tokens":
                out.status, out.reason = "truncated", "the response hit the output limit; no tool call from it was executed"
                return out
            if resp.stop_reason == "refusal":
                out.status, out.reason = "refusal", "the model declined the request"
                return out
            uses = [b for b in resp.content if b.type == "tool_use"]
            messages.append({"role": "assistant", "content": [b.to_param() for b in resp.content]})
            if not uses:
                out.status = "done"
                return out
            results = []
            for tu in uses:
                args = dict(tu.input or {})
                out.tools_called.append(tu.name)
                if tu.name not in offered:
                    res_d = {"tool": tu.name, "ok": False, "error": {"code": "not_allowed", "message": f"{tu.name} is not offered to {role}"}}
                elif object_id and args.get("object_id") not in (None, object_id):
                    res_d = {"tool": tu.name, "ok": False, "error": {"code": "not_allowed", "message": f"this step works on {object_id} only"}}
                else:
                    if tu.name == "save_notebook":
                        args["object_id"] = object_id
                        if parent:
                            args["parent_artifact_id"] = parent  # repairs always patch the failing revision
                        else:
                            args.pop("parent_artifact_id", None)
                    res = self.tools.call(run_id=run_id, role=role, tool=tu.name, arguments=args)
                    res_d = res.to_dict()
                    if res.ok and tu.name == "save_notebook":
                        out.artifact_id, out.scan_verdict = res.data["artifact_id"], res.data["scan_verdict"]
                    elif res.ok and tu.name == "request_clarification":
                        out.status = "clarification"
                    elif res.ok and tu.name == "report_scope":
                        out.scope_reported = True
                body = json.dumps(res_d, default=str)
                results.append({"type": "tool_result", "tool_use_id": tu.id, "content": body[:RESULT_CHARS], "is_error": not res_d["ok"]})
            messages.append({"role": "user", "content": results})
            if out.artifact_id:
                out.status = "saved"
                return out
            if out.status == "clarification":
                return out
        out.status, out.reason = "turn_limit", f"no result within {self.s.max_turns_per_node} turns"
        return out

    # ================================================================== run graph
    def _build_run_graph(self) -> StateGraph:
        g = StateGraph(RunState)

        def authorize(state: RunState):
            run_id = state["run_id"]
            if self._cancelling(run_id) or self.m.run(run_id)["status"] in RUN_TERMINAL:
                return Command(goto="report")
            r = self.m.run(run_id)
            ok = bool(r["approval_json"]) and r["status"] in {"approved", "running", "awaiting_agent_phase"}
            if ok:
                try:
                    self.m.check_approval(run_id)
                except RunError:
                    ok = False
            if not ok:
                self._wait(run_id, "authorize", "approval", None, run_id, None)
                return Command(goto="authorize")
            self._mark(run_id, "authorize")
            env = json.loads(self.m.run(run_id)["approval_json"])
            rep = self.m.latest_scope_report(run_id)
            planned = rep and rep["object_ids"] == sorted(env["object_ids"]) and not rep["dependencies_changed"]
            return Command(goto="reconcile_scope" if planned else "plan")

        def plan(state: RunState):
            run_id = state["run_id"]
            self._mark(run_id, "plan")
            before = (self.m.latest_scope_report(run_id) or {}).get("id")
            out = self.run_role(run_id, "planning", None, self.planning_task(run_id))
            rep = self.m.latest_scope_report(run_id)
            if out.status == "cancelled":
                return Command(goto="report")
            if out.status == "budget":
                self.m._stop_for_cap(run_id, f"model budget: {out.reason}")
                return Command(goto="report")
            if not rep or rep["id"] == before:
                reason = out.reason or "planning finished without reporting a scope"
                for o in self.m.objects(run_id):
                    if not o["is_terminal"]:
                        self._halt(run_id, o["object_id"], out if out.status != "done" else None, reason=f"planning: {reason}")
                return Command(goto="report")
            return Command(goto="reconcile_scope")

        def reconcile_scope(state: RunState):
            run_id = state["run_id"]
            self._mark(run_id, "reconcile_scope")
            rep = self.m.latest_scope_report(run_id)
            if not self.m.reconcile_scope(run_id, rep["object_ids"], rep["dependencies_changed"]):
                return Command(goto="authorize")  # back to the person before any Databricks work
            return Command(goto="sandbox")

        def sandbox(state: RunState):
            run_id = state["run_id"]
            self._mark(run_id, "sandbox")
            prov = self.m.adapter_provenance
            try:
                self.m._require_running(run_id)
                if not self.m.ledger.one("SELECT 1 AS x FROM events WHERE run_id = ? AND kind = 'provisioned'", (run_id,)):
                    self.m.provision(run_id)
                if not self.m.ledger.one("SELECT 1 AS x FROM ingestions WHERE run_id = ? AND status = 'succeeded'", (run_id,)):
                    res = self.m.ingest(run_id)
                    if res.status != "succeeded":
                        self.m._block_all(run_id, f"Bronze ingestion failed: {'; '.join(res.errors)[:200]}")
                        return Command(goto="report")
            except PermissionDenied:
                return Command(goto="report")  # provisioning already blocked every object
            except IngestionCapReached:
                return Command(goto="report")
            except RunError as e:
                self.m.ledger.event(run_id, "harness_stopped", payload={"node": "sandbox", "reason": str(e)})
                return Command(goto="authorize")
            self.m.ledger.event(run_id, "sandbox_ready", payload={"adapter": prov}, provenance=prov)
            return Command(goto="objects")

        def objects(state: RunState):
            run_id = state["run_id"]
            for oid in self.m.approved_object_ids(run_id):
                if not self.m.obj(run_id, oid)["is_terminal"]:
                    self._register(self.object_thread(run_id, oid), run_id, oid)
            if all(o["is_terminal"] for o in self.m.objects(run_id)):
                self._mark(run_id, "objects")
                return Command(goto="report")
            self._wait(run_id, "objects", "objects", None, run_id, None)
            return Command(goto="objects")

        def report(state: RunState):
            run_id = state["run_id"]
            self._mark(run_id, "report")
            self.write_report(run_id)
            return Command(goto=END)

        for name, fn in (("authorize", authorize), ("plan", plan), ("reconcile_scope", reconcile_scope), ("sandbox", sandbox),
                         ("objects", objects), ("report", report)):
            g.add_node(name, fn)
        g.add_edge(START, "authorize")
        return g

    # ================================================================== object graph
    def _build_object_graph(self) -> StateGraph:
        g = StateGraph(ObjectState)

        def ids(state: ObjectState) -> tuple[str, str, str]:
            return state["run_id"], state["object_id"], self.object_thread(state["run_id"], state["object_id"])

        def contract(state: ObjectState):
            run_id, oid, tid = ids(state)
            if self._stopped(run_id, oid):
                return Command(goto=END)
            if self.m.obj(run_id, oid)["state"] == "awaiting_clarification":
                self._wait(tid, "contract", "clarification", oid, run_id, oid)
                return Command(goto="contract")
            self._mark(tid, "contract")
            self.m.object_contract(run_id, oid)
            return Command(goto="generate_development")

        def generate_development(state: ObjectState):
            run_id, oid, tid = ids(state)
            if self._stopped(run_id, oid):
                return Command(goto=END)
            if self.m.obj(run_id, oid)["state"] == "awaiting_clarification":
                self._wait(tid, "generate_development", "clarification", oid, run_id, oid)
                return Command(goto="generate_development")
            self._mark(tid, "generate_development")
            out = self.run_role(run_id, "development", oid, self.development_task(run_id, oid))
            if out.status == "clarification":
                return Command(goto="generate_development")
            if out.status != "saved":
                self._halt(run_id, oid, out, reason=out.reason or "no Development notebook was saved")
                return Command(goto=END)
            if out.scan_verdict != "approved":
                return Command(goto="repair_development", update={"dev_artifact": out.artifact_id, "repair_reason": "scan"})
            return Command(goto="generate_qa", update={"dev_artifact": out.artifact_id})

        def generate_qa(state: ObjectState):
            run_id, oid, tid = ids(state)
            if self._stopped(run_id, oid):
                return Command(goto=END)
            self._mark(tid, "generate_qa")
            task, items = self.qa_task(run_id, oid)
            out = self.run_role(run_id, "qa", oid, task, qa_items=items)
            if out.status != "saved":
                self._halt(run_id, oid, out, reason=out.reason or "no QA notebook was saved")
                return Command(goto=END)
            if out.scan_verdict != "approved":
                return Command(goto="repair_qa", update={"qa_artifact": out.artifact_id, "repair_reason": "scan"})
            return Command(goto="submit_qa" if state.get("dev_ok") else "submit_development", update={"qa_artifact": out.artifact_id})

        def submit(kind: str):
            def node(state: ObjectState):
                run_id, oid, tid = ids(state)
                if self._stopped(run_id, oid):
                    return Command(goto=END)
                self._mark(tid, f"submit_{kind}")
                art = state["dev_artifact"] if kind == "development" else state["qa_artifact"]
                job = self._unapplied_job(run_id, oid, kind, art)
                if job is None:
                    try:
                        job = self.m.submit_notebook(run_id, oid, kind, art)
                    except CapReached:
                        return Command(goto=END)  # the run manager stopped every unfinished object for the cap
                    except PermissionDenied:
                        return Command(goto=END)  # the object is blocked with the permission reason
                    except (SubmissionRefused, RunError) as e:
                        self._halt(run_id, oid, reason=f"submission refused: {e}")
                        return Command(goto=END)
                key = "dev_submission" if kind == "development" else "qa_submission"
                return Command(goto=f"observe_{kind}", update={key: job["submission_id"]})
            return node

        def observe_development(state: ObjectState):
            run_id, oid, tid = ids(state)
            sub = state["dev_submission"]
            job = self.m.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (sub,))
            if job["state"] != "TERMINATED":
                self._wait(tid, "observe_development", "job", sub, run_id, oid)
                return Command(goto="observe_development")
            self._mark(tid, "observe_development")
            self.m.apply_job_result(job)
            o = self.m.obj(run_id, oid)
            if o["state"] == "dev_succeeded":
                return Command(goto="submit_qa", update={"dev_ok": True})
            cls = classify_failure(self.m, run_id, oid, job)
            self.m.ledger.event(run_id, "failure_classified", oid, {"kind": "development", "class": cls, "submission_id": sub})
            if o["state"] == "dev_failed" and not o["is_terminal"] and cls in REPAIRABLE:
                return Command(goto="repair_development", update={"repair_reason": "code"})
            return Command(goto=END)

        def observe_qa(state: ObjectState):
            run_id, oid, tid = ids(state)
            sub = state["qa_submission"]
            job = self.m.ledger.one("SELECT * FROM jobs WHERE submission_id = ?", (sub,))
            if job["state"] != "TERMINATED":
                self._wait(tid, "observe_qa", "job", sub, run_id, oid)
                return Command(goto="observe_qa")
            self._mark(tid, "observe_qa")
            self.m.apply_job_result(job)
            o = self.m.obj(run_id, oid)
            if o["state"] == "qa_passed":
                return Command(goto=END)
            cls = classify_failure(self.m, run_id, oid, job)
            self.m.ledger.event(run_id, "failure_classified", oid, {"kind": "qa", "class": cls, "submission_id": sub})
            if o["state"] == "awaiting_human_decision":
                return Command(goto="human_decision")  # a real assertion failure is never repaired automatically
            if o["state"] == "qa_error" and not o["is_terminal"] and cls in REPAIRABLE:
                return Command(goto="repair_qa", update={"repair_reason": "code"})
            return Command(goto=END)

        def human_decision(state: ObjectState):
            run_id, oid, tid = ids(state)
            if self._stopped(run_id, oid):
                return Command(goto=END)
            st = self.m.obj(run_id, oid)["state"]
            if st == "awaiting_human_decision":
                self._wait(tid, "human_decision", "decision", oid, run_id, oid)
                return Command(goto="human_decision")
            self._mark(tid, "human_decision")
            if st == "repairing":
                return Command(goto="repair_development", update={"repair_reason": "human"})
            if st == "contract_ready":
                return Command(goto="generate_qa")  # a new QA revision from a new manifest; Development is unchanged
            return Command(goto=END)

        def repair(kind: str):
            def node(state: ObjectState):
                run_id, oid, tid = ids(state)
                if self._stopped(run_id, oid):
                    return Command(goto=END)
                self._mark(tid, f"repair_{kind}")
                reason = state.get("repair_reason", "code")
                art_key = "dev_artifact" if kind == "development" else "qa_artifact"
                current = state[art_key]
                if reason != "human":
                    try:
                        self.m.use_repair_round(run_id, oid, kind, scan=reason == "scan")
                    except RunError as e:
                        self._halt(run_id, oid, reason=str(e))
                        return Command(goto=END)
                self.m.ledger.event(run_id, "repair_round", oid, {"kind": kind, "reason": reason, "revision": current})
                if kind == "development":
                    out = self.run_role(run_id, "development_repair", oid, self.development_repair_task(run_id, oid, current, reason),
                                        parent=current)
                else:
                    task, items = self.qa_repair_task(run_id, oid, current, reason)
                    out = self.run_role(run_id, "qa_repair", oid, task, parent=current, qa_items=items)
                if out.status != "saved":
                    self._halt(run_id, oid, out, reason=out.reason or f"no repaired {kind} notebook was saved")
                    return Command(goto=END)
                self._store_diff(run_id, oid, current, out.artifact_id, kind)
                if out.scan_verdict != "approved":
                    return Command(goto=f"repair_{kind}", update={art_key: out.artifact_id, "repair_reason": "scan"})
                if kind == "development":
                    nxt = "submit_development" if state.get("qa_artifact") else "generate_qa"
                    return Command(goto=nxt, update={art_key: out.artifact_id})
                if not state.get("dev_ok"):
                    return Command(goto="submit_development", update={art_key: out.artifact_id})
                return Command(goto="submit_qa", update={art_key: out.artifact_id})
            return node

        for name, fn in (("contract", contract), ("generate_development", generate_development), ("generate_qa", generate_qa),
                         ("submit_development", submit("development")), ("observe_development", observe_development),
                         ("submit_qa", submit("qa")), ("observe_qa", observe_qa), ("human_decision", human_decision),
                         ("repair_development", repair("development")), ("repair_qa", repair("qa"))):
            g.add_node(name, fn)
        g.add_edge(START, "contract")
        return g

    # ================================================================== report
    def report_facts(self, run_id: str) -> dict:
        m = self.m
        summary = m.summary(run_id)
        objs = []
        for o in summary["objects"]:
            oid = o["object_id"]
            revs = [{"artifact_id": a["artifact_id"], "type": a["artifact_type"], "sha256": a["sha256"], "parent_id": a["parent_id"],
                     "produced_by": a["produced_by"]}
                    for a in m.store.list(run_id, oid) if a["artifact_type"] in {"development_notebook", "qa_notebook"}]
            jobs = [{k: j[k] for k in ("submission_id", "kind", "artifact_id", "databricks_run_id", "run_as", "state", "result_state",
                                       "failure_class", "attempt")}
                    for j in m.ledger.all("SELECT * FROM jobs WHERE run_id = ? AND object_id = ? ORDER BY submitted_at", (run_id, oid))]
            ev = [{k: e[k] for k in ("submission_id", "outcome", "verdict", "reason", "evidence_path", "claimed_sha256", "actual_sha256")}
                  for e in m.ledger.all("SELECT * FROM qa_evidence WHERE run_id = ? AND object_id = ? ORDER BY id", (run_id, oid))]
            decisions = m.ledger.all("SELECT decision, by, notes, at FROM human_decisions WHERE run_id = ? AND object_id = ? ORDER BY id", (run_id, oid))
            objs.append({**o, "revisions": revs, "jobs": jobs, "qa_evidence": ev, "human_decisions": decisions,
                         "outstanding": ("human decision" if o["state"] == "awaiting_human_decision" else
                                         "clarification" if o["state"] == "awaiting_clarification" else
                                         "signoff" if o["signoff"] == "pending" else None)})
        intake = m.intake(run_id)
        calls = m.ledger.all("SELECT provenance, estimated_cost FROM model_calls WHERE run_id = ?", (run_id,))
        return {
            "run_id": run_id, "status": summary["status"], "stop_reason": summary["stop_reason"],
            "databricks_evidence": "MOCK (fake workspace; no real Databricks job ran)" if m.synthetic else "LIVE",
            "model_evidence": sorted({c["provenance"] or "unknown" for c in calls}) or ["none"],
            "inputs": {"workbook_sha256": intake.get("workbook_sha256"),
                       "sources": [{"file": s["file_name"], "sha256": s.get("sha256")} for s in intake.get("sources", [])]},
            "objects": objs,
            "jobs": summary["jobs"],
            "model": {**self.gateway.status(run_id), "calls": len(calls)},
            "signoff_summary": summary["signoff_summary"],
            "generated_at": now(),
        }

    def write_report(self, run_id: str) -> dict:
        facts = self.report_facts(run_id)
        narrative, narrative_status = None, "not generated"
        if not self._cancelling(run_id) and self.transport is not None:
            out = self.run_role(run_id, "reporting", None, "Run facts (recorded by the backend):\n" + json.dumps(facts, default=str, indent=1))
            if out.status == "done" and out.summary:
                narrative, narrative_status = out.summary, self.transport.provenance
            else:
                narrative_status = f"not generated ({out.status})"
        report = {"facts": facts, "narrative": narrative, "narrative_provenance": narrative_status,
                  "note": "Facts come from the ledger. The narrative is a model summary of those facts and is never evidence."}
        art = self.m.store.put(run_id=run_id, artifact_type="run_report", produced_by="harness",
                               data=json.dumps(report, indent=2, default=str).encode())
        self.m.ledger.event(run_id, "run_report", payload={"artifact_id": art["artifact_id"], "status": facts["status"],
                                                           "narrative": narrative_status})
        return report

    # ================================================================== driver
    def _ready(self, run_id: str, wait: dict) -> bool:
        r = self.m.run(run_id)
        if r["stop_reason"] == "cancel_requested" or r["status"] in RUN_TERMINAL or (r["stop_reason"] or "").startswith("cap:"):
            return True
        what, ref, oid = wait.get("waiting_for"), wait.get("ref"), wait.get("object_id")
        if what == "approval":
            if not r["approval_json"] or r["status"] not in {"approved", "running", "awaiting_agent_phase"}:
                return False
            try:
                self.m.check_approval(run_id)
            except RunError:
                return False
            return True
        if what == "objects":
            return all(o["is_terminal"] for o in self.m.objects(run_id))
        if what == "job":
            job = self.m.ledger.one("SELECT state FROM jobs WHERE submission_id = ?", (ref,))
            return bool(job) and job["state"] == "TERMINATED"
        if what == "clarification":
            return self.m.obj(run_id, oid)["state"] != "awaiting_clarification"
        if what == "decision":
            return self.m.obj(run_id, oid)["state"] != "awaiting_human_decision"
        return False

    def _step(self, thread_id: str, graph, initial: dict, run_id: str, object_id: str | None) -> bool:
        cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}
        snap = graph.get_state(cfg)
        try:
            if not snap.values and not snap.next:
                if snap.metadata is not None:
                    return False  # finished thread with empty state (should not happen)
                graph.invoke(initial, cfg)
                return True
            if not snap.next:
                return False
            waits = [i.value for t in snap.tasks for i in t.interrupts]
            if not waits:
                graph.invoke(None, cfg)  # interrupted by a crash or restart mid-step: continue from the checkpoint
                return True
            if self._ready(run_id, waits[0]):
                graph.invoke(Command(resume=True), cfg)
                return True
            return False
        except Exception as e:  # noqa: BLE001 - recorded, and the object is stopped truthfully
            self.m.ledger.event(run_id, "harness_error", object_id, {"thread": thread_id, "error": f"{type(e).__name__}: {str(e)[:500]}"})
            self._mark(thread_id, "error", "error", type(e).__name__)
            if object_id:
                self._halt(run_id, object_id, reason=f"harness error: {type(e).__name__}")
            return False

    def _finished(self, thread_id: str, graph) -> bool:
        snap = graph.get_state({"configurable": {"thread_id": thread_id}})
        return bool(snap.values) and not snap.next

    def begin(self, run_id: str) -> None:
        """Register the run's thread. The graph starts at `authorize`, so nothing runs without an approval."""
        self.m.run(run_id)
        self._register(run_id, run_id, None)

    def advance(self, run_id: str, max_rounds: int = 60) -> dict:
        """Drive the run's threads until none can progress: every remaining thread waits on a person, a job or approval."""
        with self._lock:
            self.begin(run_id)
            for _ in range(max_rounds):
                if self.inline_watcher:
                    self.watcher.poll_once(run_id)
                progressed = False
                for t in self.threads(run_id):
                    if t["waiting_for"] == "error":
                        continue
                    if t["object_id"] is None:
                        progressed |= self._step(t["thread_id"], self.run_graph, {"run_id": run_id}, run_id, None)
                    else:
                        progressed |= self._step(t["thread_id"], self.object_graph, {"run_id": run_id, "object_id": t["object_id"]},
                                                 run_id, t["object_id"])
                if self.m.run(run_id)["status"] == "cancellation_pending":
                    self.m.confirm_cancellation(run_id)
                if not progressed:
                    break
            return self.status(run_id)

    def status(self, run_id: str) -> dict:
        threads = []
        for t in self.threads(run_id):
            graph = self.run_graph if t["object_id"] is None else self.object_graph
            threads.append({**{k: t[k] for k in ("thread_id", "object_id", "waiting_for", "waiting_ref", "last_node")},
                            "finished": self._finished(t["thread_id"], graph)})
        return {"run_id": run_id, "status": self.m.run(run_id)["status"], "threads": threads}
