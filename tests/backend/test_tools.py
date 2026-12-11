"""Typed tool surface: schemas, role scoping, QA independence and run-manager enforcement."""
import json

import pytest

from dbxauto.knowledge import KnowledgeBase
from dbxauto.tools import CATALOG, ROLES, SideEffect, ToolRegistry
from helpers import DEV_NOTEBOOK, QA_NOTEBOOK, approved_run


@pytest.fixture
def reg(mgr):
    return ToolRegistry(mgr)


@pytest.fixture
def run_id(mgr):
    return approved_run(mgr)


def call(reg, run_id, role, tool, **args):
    return reg.call(run_id=run_id, role=role, tool=tool, arguments=args)


def test_catalog_is_compact_and_fully_described():
    assert len(CATALOG) <= 15
    names = [t.name for t in CATALOG]
    assert len(names) == len(set(names))
    for t in CATALOG:
        s = t.schema()
        assert s["input_schema"]["type"] == "object" and len(t.description) > 40
        assert t.roles and set(t.roles) <= set(ROLES) and t.timeout_seconds > 0
        json.dumps(s)


def test_schemas_use_only_strict_tool_keywords():
    # Strict tool use rejects length and numeric bounds (the API returned 400 for maxItems); the input
    # models still enforce them when a call is validated.
    banned = {"maxItems", "minLength", "maxLength", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf"}

    def walk(node):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ("properties", "$defs"):
                    for sub in v.values():
                        yield from walk(sub)
                    continue
                assert k not in banned, k
                if k == "minItems":
                    assert v in (0, 1)
                yield k
                yield from walk(v)
        elif isinstance(node, list):
            for v in node:
                yield from walk(v)

    for t in CATALOG:
        list(walk(t.schema()["input_schema"]))


def test_limits_still_enforced_after_schema_relaxation(reg, run_id):
    r = call(reg, run_id, "planning", "report_scope", object_ids=[f"O{i:02d}" for i in range(21)])
    assert not r.ok and r.error.code == "invalid_input"


def test_no_tool_takes_run_or_role_from_the_model():
    for t in CATALOG:
        props = t.schema()["input_schema"].get("properties", {})
        assert not {"run_id", "role", "run_as", "principal", "sql"} & set(props), t.name


def test_only_run_notebook_is_chargeable():
    assert [t.name for t in CATALOG if t.side_effect is SideEffect.CHARGEABLE] == ["run_notebook"]


def test_human_only_operations_are_not_tools():
    names = {t.name for t in CATALOG}
    assert not names & {"approve_run", "record_signoff", "cancel_run", "answer_clarification", "provision_sandbox", "execute_sql"}


def test_role_tool_sets(reg):
    dev = {t.name for t in reg.specs_for("development")}
    qa = {t.name for t in reg.specs_for("qa")}
    assert "get_qa_evidence" not in dev and "report_scope" not in dev
    assert "report_scope" in {t.name for t in reg.specs_for("planning")}
    assert "run_notebook" not in {t.name for t in reg.specs_for("reporting")}
    assert "get_qa_evidence" in qa


def test_unknown_and_disallowed_tools(reg, run_id):
    assert call(reg, run_id, "qa", "drop_everything").error.code == "not_found"
    assert call(reg, run_id, "development", "get_qa_evidence", object_id="O02").error.code == "not_allowed"
    assert call(reg, run_id, "reporting", "run_notebook", object_id="O02", artifact_id="x").error.code == "not_allowed"


def test_input_validation(reg, run_id):
    r = call(reg, run_id, "development", "get_object_contract", object_id="O02; DROP")
    assert r.error.code == "invalid_input"
    r = reg.call(run_id=run_id, role="development", tool="get_object_contract", arguments={"object_id": "O02", "run_id": "other"})
    assert r.error.code == "invalid_input"


def test_contract_is_scoped_hashed_and_stored(reg, run_id, mgr):
    r = call(reg, run_id, "development", "get_object_contract", object_id="O02")
    assert r.ok, r.error
    c = r.data["contract"]
    assert c["object"]["values"]["Target Table"] == "curated_claim_reconciliation"
    sheets = {s["sheet"] for s in c["object_rows"]}
    assert {"Mappings", "Rules", "Joins", "QA_Scenarios", "Lineage"} <= sheets
    assert all(row["values"].get("Object ID") == "O02" for s in c["object_rows"] for row in s["rows"])
    assert set(c["tables"]) == {"claims", "claim_lines"}
    again = call(reg, run_id, "qa", "get_object_contract", object_id="O02")
    assert again.data["artifact_id"] == r.data["artifact_id"]
    assert mgr.obj(run_id, "O02")["state"] == "contract_ready"
    assert call(reg, run_id, "qa", "get_object_contract", object_id="O09").error.code == "refused"


def test_bronze_schema_has_no_rows(reg, run_id):
    r = call(reg, run_id, "qa", "get_bronze_schema", tables=["claims"])
    t = r.data["tables"][0]
    assert t["table"].endswith(".claims") and t["rows"] > 0 and all(c["type"] == "string" for c in t["columns"])
    assert "data" not in t and "_source_row_number" in t["audit_columns"]


def test_knowledge_is_role_scoped(reg, run_id):
    kb = reg.kb
    hidden = [p.id for p in kb.pages.values() if not p.qa_retrievable]
    assert hidden
    assert call(reg, run_id, "qa", "get_knowledge_page", page_id=hidden[0]).error.code == "not_found"
    assert call(reg, run_id, "planning", "get_knowledge_page", page_id=hidden[0]).ok
    r = call(reg, run_id, "qa", "search_knowledge", query="idempotent curated writes merge overwrite", limit=10)
    assert all(kb.pages[h["page_id"]].qa_retrievable for h in r.data["results"])


def test_knowledge_index_excludes_eval():
    kb = KnowledgeBase()
    assert all("eval" not in p.path.parts for p in kb.pages.values())
    with pytest.raises(ValueError):
        KnowledgeBase(kb.root.parent / "eval")


def test_notebook_kind_follows_role(reg, run_id, mgr):
    r = call(reg, run_id, "development", "save_notebook", object_id="O02", source=DEV_NOTEBOOK.format(behavior="dev_ok"))
    assert r.ok and r.data["kind"] == "development" and r.data["scan_verdict"] == "approved"
    dev_art = r.data["artifact_id"]
    # QA can neither run nor read the Development notebook
    assert call(reg, run_id, "qa", "run_notebook", object_id="O02", artifact_id=dev_art).error.code == "refused"
    assert call(reg, run_id, "qa", "get_notebook", artifact_id=dev_art).error.code == "refused"
    assert call(reg, run_id, "qa_repair", "get_notebook", artifact_id=dev_art).error.code == "refused"
    q = call(reg, run_id, "qa", "save_notebook", object_id="O02", source=QA_NOTEBOOK.format(behavior="qa_ok"))
    assert call(reg, run_id, "development_repair", "get_notebook", artifact_id=q.data["artifact_id"]).error.code == "refused"


def test_full_object_through_tools(reg, run_id, mgr):
    d = call(reg, run_id, "development", "save_notebook", object_id="O02", source=DEV_NOTEBOOK.format(behavior="dev_ok"))
    q = call(reg, run_id, "qa", "save_notebook", object_id="O02", source=QA_NOTEBOOK.format(behavior="qa_ok"))
    early = call(reg, run_id, "qa", "run_notebook", object_id="O02", artifact_id=q.data["artifact_id"])
    assert early.error.code == "refused"
    j = call(reg, run_id, "development", "run_notebook", object_id="O02", artifact_id=d.data["artifact_id"])
    assert j.ok and j.data["run_as"] == mgr.s.development_id
    res = call(reg, run_id, "development", "get_job_result", submission_id=j.data["submission_id"])
    assert res.data["result_state"] == "SUCCESS" and res.data["object_state"] == "dev_succeeded"
    jq = call(reg, run_id, "qa", "run_notebook", object_id="O02", artifact_id=q.data["artifact_id"])
    assert jq.ok and jq.data["run_as"] == mgr.s.qa_id
    assert call(reg, run_id, "development", "get_job_result", submission_id=jq.data["submission_id"]).error.code == "refused"
    ev = call(reg, run_id, "qa", "get_qa_evidence", object_id="O02")
    assert ev.data["records"][0]["outcome"] == "qa_passed"
    summary = call(reg, run_id, "reporting", "get_run_summary")
    assert {o["object_id"]: o["state"] for o in summary.data["objects"]}["O02"] == "qa_passed"


def test_failed_job_returns_bounded_trace(reg, run_id):
    d = call(reg, run_id, "development", "save_notebook", object_id="O02", source=DEV_NOTEBOOK.format(behavior="dev_crash"))
    j = call(reg, run_id, "development", "run_notebook", object_id="O02", artifact_id=d.data["artifact_id"])
    r = call(reg, run_id, "development", "get_job_result", submission_id=j.data["submission_id"])
    assert r.data["failure_class"] == "code_exception" and "UNRESOLVED_COLUMN" in r.data["error_trace"]
    assert r.data["object_state"] == "dev_failed"


def test_rejected_scan_reports_findings(reg, run_id, mgr):
    r = call(reg, run_id, "development", "save_notebook", object_id="O02", source=DEV_NOTEBOOK.format(behavior="x") + "\nimport os\n")
    assert r.ok and r.data["scan_verdict"] == "rejected" and r.data["findings"]
    assert r.data["object_state"] == "scan_rejected"
    assert call(reg, run_id, "development", "run_notebook", object_id="O02", artifact_id=r.data["artifact_id"]).error.code == "refused"


def test_clarification_pauses_and_resumes(reg, run_id, mgr):
    r = call(reg, run_id, "planning", "request_clarification", object_id="O01",
             question="Which age reference date applies when encounter_date is blank?", rule_refs=["O01-R05"])
    assert r.ok and mgr.obj(run_id, "O01")["state"] == "awaiting_clarification"
    assert call(reg, run_id, "development", "save_notebook", object_id="O02", source=DEV_NOTEBOOK.format(behavior="dev_ok")).ok
    mgr.answer_clarification(run_id, "O01", r.data["clarification_id"], "Use the run date.", "reviewer")
    assert mgr.obj(run_id, "O01")["state"] == "contract_ready"
    c = call(reg, run_id, "development", "get_object_contract", object_id="O01").data["contract"]
    assert c["clarifications"][0]["answer"] == "Use the run date."


def test_scope_report_is_recorded_for_the_harness_to_reconcile(reg, run_id, mgr):
    assert call(reg, run_id, "planning", "report_scope", object_ids=["O01", "O02"]).data["matches_approval"]
    r = call(reg, run_id, "planning", "report_scope", object_ids=["O01"])
    assert r.ok and not r.data["matches_approval"]
    # The tool only records; the run changes state when the harness's reconcile_scope step compares the report.
    assert mgr.run(run_id)["status"] == "running"
    assert mgr.latest_scope_report(run_id)["object_ids"] == ["O01"]
    assert not mgr.reconcile_scope(run_id, mgr.latest_scope_report(run_id)["object_ids"])
    assert mgr.run(run_id)["status"] == "awaiting_approval"


def test_every_call_is_logged(reg, run_id, mgr):
    call(reg, run_id, "qa", "search_knowledge", query="grain")
    call(reg, run_id, "development", "get_qa_evidence", object_id="O02")
    logged = [e for e in mgr.ledger.events_since(run_id, 0) if e["kind"] == "tool_call"]
    assert len(logged) == 2 and logged[1]["payload"]["error"] == "not_allowed"


def test_alternate_layout_contract(env):
    from pathlib import Path

    from dbxauto.runs import Approval
    _, _, mgr = env
    d = Path(__file__).resolve().parents[2] / "sample-data/alternate"
    run_id, rep = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=(d / "domd.xlsx").read_bytes(),
                                 files={p.name: p.read_bytes() for p in d.glob("*.csv")})
    mgr.approve(run_id, Approval(approved_by="t"))
    mgr.provision(run_id)
    assert len(mgr.ingest(run_id).tables) == 5
    r = ToolRegistry(mgr).call(run_id=run_id, role="qa", tool="get_object_contract", arguments={"object_id": "O01"})
    c = r.data["contract"]
    assert [s["sheet"] for s in c["object_rows"]][0] == "O01 Mapping" and len(c["object_rows"][0]["rows"]) == 8
    assert "visit_types" in c["tables"] and any(s["sheet"] == "Lookups" for s in c["source_rows"])
