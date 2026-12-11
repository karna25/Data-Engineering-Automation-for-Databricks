import pytest

from dbxauto.scanner import ScanPolicy, scan_notebook
from helpers import DEV_NOTEBOOK, QA_NOTEBOOK

CUR = "poc_dev.run_r20261210abcd_curated"
EVD = "/Volumes/poc_dev/run_r20261210abcd_evidence/qa_evidence/O02/"
PARAMS = {"run_id": "r20261210abcd", "object_id": "O02", "bronze_schema": "poc_dev.run_r20261210abcd_bronze",
          "curated_schema": CUR, "dev_revision_sha": "x", "qa_revision_sha": "y", "evidence_path": EVD + "y.json"}


def scan(src, role="development"):
    return scan_notebook(src, ScanPolicy(role=role, params=PARAMS, curated_schema=CUR, evidence_volume_path=EVD))


def rules(res):
    return {f.rule for f in res.findings}


def test_templates_pass():
    assert scan(DEV_NOTEBOOK.format(behavior="x")).approved
    assert scan(QA_NOTEBOOK.format(behavior="x"), "qa").approved


@pytest.mark.parametrize("snippet", [
    "import os",
    "import subprocess",
    "import requests",
    "__import__('os')",
    "eval('1')",
    "exec('x=1')",
    "open('/etc/passwd')",
    "dbutils.secrets.get('s', 'k')",
    "dbutils.notebook.run('other', 60)",
    "spark.sql('DROP TABLE poc_dev.other.t')",
    "spark.sql('GRANT SELECT ON TABLE x TO y')",
    "df = spark.table('a'); df.write.saveAsTable('poc_dev.other_schema.t')",
    "spark.sql(some_variable)",
    "x = 'https://example.invalid/data'",
    "token = 'dapi0123456789abcdef0123456789abcdef'",
])
def test_development_rejections(snippet):
    res = scan(DEV_NOTEBOOK.format(behavior="x") + "\n" + snippet + "\n")
    assert not res.approved, snippet


def test_qa_may_not_write_tables():
    res = scan(QA_NOTEBOOK.format(behavior="x") + f"\nspark.table('a').write.saveAsTable('{CUR}.t')\n", "qa")
    assert not res.approved and "DESTINATION" in rules(res)


def test_qa_put_outside_evidence_path_is_rejected():
    res = scan(QA_NOTEBOOK.format(behavior="x") + "\ndbutils.fs.put('/Volumes/poc_dev/other/x.json', 'x', True)\n", "qa")
    assert not res.approved


def test_development_may_not_put_files():
    res = scan(DEV_NOTEBOOK.format(behavior="x") + f"\ndbutils.fs.put('{EVD}x.json', 'x', True)\n")
    assert not res.approved


def test_magic_cells_rejected():
    res = scan(DEV_NOTEBOOK.format(behavior="x") + "\n# COMMAND ----------\n# MAGIC %sh ls /\n")
    assert not res.approved and "MAGIC" in rules(res)


def test_syntax_error_fails_closed():
    res = scan("# Databricks notebook source\ndef broken(:\n")
    assert not res.approved and "UNPARSEABLE" in rules(res)


def test_resolved_sql_inside_curated_is_allowed():
    src = DEV_NOTEBOOK.format(behavior="x") + "\nspark.sql(f\"CREATE OR REPLACE TABLE {curated}.t2 AS SELECT 1 AS a\")\n"
    assert scan(src).approved


# Patterns from live run r202612115vqi that the scanner wrongly rejected.
def test_merge_update_set_is_not_a_write_target():
    src = DEV_NOTEBOOK.format(behavior="x") + (
        '\nspark.sql(f"""MERGE INTO {curated}.t2 AS t USING src AS s ON t.k = s.k\n'
        'WHEN MATCHED THEN UPDATE SET t.a = s.a\nWHEN NOT MATCHED THEN INSERT *""")\n')
    assert scan(src).approved


def test_merge_into_another_schema_is_still_rejected():
    src = DEV_NOTEBOOK.format(behavior="x") + (
        '\nspark.sql("MERGE INTO poc_dev.other.t AS t USING s ON 1=1 WHEN MATCHED THEN UPDATE SET t.a = 1")\n')
    assert "DESTINATION" in rules(scan(src))


def test_stripped_widget_values_resolve():
    src = DEV_NOTEBOOK.format(behavior="x") + (
        '\ncs = dbutils.widgets.get("curated_schema").strip()\n'
        'spark.sql(f"CREATE TABLE IF NOT EXISTS {cs}.t3 (a INT) USING DELTA")\n')
    assert scan(src).approved


def test_notebook_exit_allowed_but_not_run_or_context():
    base = DEV_NOTEBOOK.format(behavior="x") + "\n"
    assert scan(base + 'dbutils.notebook.exit("{}")\n').approved
    for bad in ('dbutils.notebook.run("x", 60)', "ctx = dbutils.notebook.entry_point", "nb = dbutils.notebook"):
        res = scan(base + bad + "\n")
        assert [f.rule for f in res.findings] == ["NOTEBOOK_RUN"], bad


def test_dataframe_caching_is_rejected_for_serverless():
    for bad in ("df = spark.table('x'); df.cache()", "df = spark.table('x').persist()"):
        assert "SERVERLESS" in rules(scan(DEV_NOTEBOOK.format(behavior="x") + "\n" + bad + "\n")), bad
