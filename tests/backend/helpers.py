"""Test doubles: realistic notebook sources plus fake executors keyed by a behavior tag in a comment."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from pathlib import Path

from dbxauto.config import Settings
from dbxauto.databricks.fake import FakeDatabricks, NotebookContext
from dbxauto.evidence import verdict_of
from dbxauto.runs import Approval, RunManager

ROOT = Path(__file__).resolve().parents[2]
FLAGSHIP = ROOT / "sample-data" / "flagship"

DEV_NOTEBOOK = '''# Databricks notebook source
# test-behavior: {behavior}
from pyspark.sql import functions as F

bronze = dbutils.widgets.get("bronze_schema")
curated = dbutils.widgets.get("curated_schema")
run_id = dbutils.widgets.get("run_id")

# COMMAND ----------
claims = spark.table(f"{{bronze}}.claims").where("claim_status <> 'VOID'")
lines = spark.table(f"{{bronze}}.claim_lines").where("is_void <> 'Y'")
totals = lines.groupBy("claim_id").agg(F.count("*").alias("line_count"))
out = claims.join(totals, "claim_id", "left").withColumn("_run_id", F.lit(run_id))
out.write.mode("overwrite").saveAsTable(f"{{curated}}.curated_claim_reconciliation")

# COMMAND ----------
dbutils.notebook.exit(json.dumps({{"status": "OK"}}))
'''.replace("dbutils.notebook.exit(json.dumps({{\"status\": \"OK\"}}))", "print('done')")

QA_NOTEBOOK = '''# Databricks notebook source
# test-behavior: {behavior}
import json
import hashlib

curated = dbutils.widgets.get("curated_schema")
bronze = dbutils.widgets.get("bronze_schema")
evidence_path = dbutils.widgets.get("evidence_path")

# COMMAND ----------
spark.table(f"{{curated}}.curated_claim_reconciliation").createOrReplaceTempView("actual")
spark.table(f"{{bronze}}.claims").createOrReplaceTempView("claims_src")
dup = spark.sql("SELECT claim_id FROM actual GROUP BY claim_id HAVING COUNT(*) > 1").count()

# COMMAND ----------
payload = json.dumps({{"assertions": []}})
dbutils.fs.put(evidence_path, payload, True)
'''


def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


def fake_for(s: Settings) -> FakeDatabricks:
    fake = FakeDatabricks()
    fake.grant_catalog(s.orchestrator_id, "USE CATALOG", "CREATE SCHEMA")
    for p in (s.development_id, s.qa_id):
        fake.grant_catalog(p, "USE CATALOG")
    fake.allow_run_as(s.orchestrator_id, s.development_id, s.qa_id)
    fake.executor = executor
    return fake


def flagship_upload() -> tuple[bytes, dict[str, bytes]]:
    return (FLAGSHIP / "domd.xlsx").read_bytes(), {p.name: p.read_bytes() for p in FLAGSHIP.glob("*.csv")}


def approved_run(mgr: RunManager, *, provision: bool = True) -> str:
    wb, files = flagship_upload()
    run_id, _ = mgr.create_run(instruction="build", workbook_name="domd.xlsx", workbook=wb, files=files)
    mgr.approve(run_id, Approval(approved_by="tester"))
    if provision:
        mgr.provision(run_id)
        mgr.ingest(run_id)
    return run_id


def _behavior(source: str) -> str:
    for line in source.splitlines():
        if line.startswith("# test-behavior:"):
            return line.split(":", 1)[1].strip()
    raise RuntimeError("no behavior tag")


def _o02_rows(ctx: NotebookContext) -> list[dict]:
    b = ctx.params["bronze_schema"]
    claims = [c for c in ctx.read_table(f"{b}.claims") if c["claim_status"] != "VOID"]
    lines = [x for x in ctx.read_table(f"{b}.claim_lines") if x["is_void"] != "Y"]
    out = []
    for c in claims:
        mine = [x for x in lines if x["claim_id"] == c["claim_id"]]
        out.append({"claim_id": c["claim_id"], "line_count": len(mine),
                    "billed_amount_total": str(sum((Decimal(x["billed_amount"]) for x in mine), Decimal("0.00"))),
                    "_run_id": ctx.params["run_id"], "_dev_revision_sha": ctx.params["dev_revision_sha"]})
    return out


def _write_evidence(ctx: NotebookContext, assertions: list[dict], *, tamper: bool = False, skip_file: bool = False) -> None:
    p = ctx.params
    body = json.dumps({"schema_version": "1.0", "run_id": p["run_id"], "object_id": p["object_id"],
                       "qa_revision_hash": p["qa_revision_sha"], "assertions": assertions}).encode()
    if not skip_file:
        ctx.put_file(p["evidence_path"], body)
    counts = {s: sum(a["status"] == s for a in assertions) for s in ("pass", "fail", "error", "skipped")}
    digest = hashlib.sha256(body).hexdigest()
    ctx.exit(json.dumps({"schema_version": "1.0", "run_id": p["run_id"], "object_id": p["object_id"],
                         "qa_revision_hash": p["qa_revision_sha"], "counts": counts, "verdict": verdict_of(assertions),
                         "evidence_path": p["evidence_path"], "evidence_sha256": "0" * 64 if tamper else digest}))


def _assertion(aid: str, status: str, expected, observed) -> dict:
    return {"assertion_id": aid, "description": "grain check", "rule_ref": "O02-R01", "expected": expected,
            "observed": observed, "status": status, "offending_keys_sample": [], "offending_count": 0}


def executor(source: str, ctx: NotebookContext) -> None:
    b = _behavior(source)
    curated = f"{ctx.params['curated_schema']}.curated_claim_reconciliation"
    if b == "dev_ok":
        ctx.write_table(curated, _o02_rows(ctx))
    elif b == "dev_append":
        ctx.write_table(curated, _o02_rows(ctx), mode="append")
    elif b == "dev_crash":
        raise RuntimeError("[UNRESOLVED_COLUMN] column `billed_amt` cannot be resolved")
    elif b == "dev_write_bronze":
        ctx.write_table(f"{ctx.params['bronze_schema']}.claims", [])
    elif b in {"qa_ok", "qa_fail", "qa_tamper", "qa_missing_file"}:
        rows = ctx.read_table(curated)
        keys = [r["claim_id"] for r in rows]
        dup = len(keys) - len(set(keys))
        status = "pass" if dup == 0 and b != "qa_fail" else "fail"
        _write_evidence(ctx, [_assertion("O02-A01", status, 0, dup)], tamper=b == "qa_tamper", skip_file=b == "qa_missing_file")
    elif b == "qa_write_curated":
        ctx.write_table(curated, [])
    elif b == "qa_crash":
        raise RuntimeError("[TABLE_OR_VIEW_NOT_FOUND] actual_view")
    else:
        raise RuntimeError(f"unknown behavior {b}")
