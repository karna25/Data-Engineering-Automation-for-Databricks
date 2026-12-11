# Databricks notebook source
# O02 - Curated Claim Reconciliation (Development)
# Contract: object_contract:O02:r202612115npd:r2
# Rules: O02-R01 .. O02-R06. Grain: one row per claim_id. Write: MERGE on claim_id.

import hashlib
import json

from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, IntegerType, StringType

# COMMAND ----------

run_id = dbutils.widgets.get("run_id").strip()
object_id = dbutils.widgets.get("object_id").strip()
bronze_schema = dbutils.widgets.get("bronze_schema").strip()
curated_schema = dbutils.widgets.get("curated_schema").strip()

if object_id != "O02":
    raise ValueError("This notebook builds object O02 only; got " + object_id)

# Development revision hash: taken from an optional job parameter if supplied,
# otherwise a deterministic hash of this notebook's logic version label.
DEV_LOGIC_VERSION = "O02-dev-notebook:contract-r2:rules-R01-R06:v1"
try:
    dev_revision_sha = dbutils.widgets.get("dev_revision_sha").strip()
except Exception:
    dev_revision_sha = ""
if not dev_revision_sha:
    dev_revision_sha = hashlib.sha256(DEV_LOGIC_VERSION.encode("utf-8")).hexdigest()

# COMMAND ----------

# Read Bronze (all raw strings)
claims_raw = spark.table(f"{bronze_schema}.claims")
lines_raw = spark.table(f"{bronze_schema}.claim_lines")

# COMMAND ----------

# O02-R01: claim headers - trim ids, exclude VOID claims (claims with null status are kept)
claims = (
    claims_raw
    .withColumn("claim_id", F.trim(F.col("claim_id")))
    .withColumn("encounter_id", F.trim(F.col("encounter_id")))
    .filter(F.coalesce(F.trim(F.col("claim_status")), F.lit("")) != F.lit("VOID"))
)

# Source-grain validation: one header per trimmed claim_id among non-void claims
dup_claims = claims.groupBy("claim_id").count().filter(F.col("count") > 1)
n_dup_claims = dup_claims.count()
if n_dup_claims > 0:
    raise ValueError(f"O02-R01 violated: {n_dup_claims} duplicate non-void claim_id values after trim")

# O02-R05: header billed total - remove thousands separators, cast straight to decimal(12,2)
claims = claims.withColumn(
    "header_billed_total",
    F.expr("try_cast(regexp_replace(trim(billed_total_reported), ',', '') AS DECIMAL(12,2))"),
)
bad_header = claims.filter(
    F.col("billed_total_reported").isNotNull() & F.col("header_billed_total").isNull()
).count()
if bad_header > 0:
    raise ValueError(f"O02-R05: {bad_header} billed_total_reported values could not be parsed as decimal(12,2)")

# COMMAND ----------

# O02-R02: lines - trim claim_id, ignore voided lines (is_void = 'Y')
lines = (
    lines_raw
    .withColumn("claim_id", F.trim(F.col("claim_id")))
    .filter(F.coalesce(F.trim(F.col("is_void")), F.lit("")) != F.lit("Y"))
)

# Ignore lines whose claim is void or absent (semi join to kept claim headers)
kept_claim_ids = claims.select("claim_id")
lines = lines.join(kept_claim_ids, on="claim_id", how="left_semi")

# Exact decimal casts (never floating point) - O02-R03 / O02-R06
lines = (
    lines
    .withColumn("quantity_d", F.expr("try_cast(trim(quantity) AS DECIMAL(18,3))"))
    .withColumn("unit_price_d", F.expr("try_cast(trim(unit_price) AS DECIMAL(18,3))"))
    .withColumn("billed_amount_d", F.expr("try_cast(trim(billed_amount) AS DECIMAL(14,2))"))
    .withColumn("paid_amount_d", F.expr("try_cast(trim(paid_amount) AS DECIMAL(14,2))"))
)

# Line-level validation: numeric fields must parse on lines that feed the target
bad_numeric = lines.filter(
    F.col("quantity_d").isNull()
    | F.col("unit_price_d").isNull()
    | F.col("billed_amount_d").isNull()
    | F.col("paid_amount_d").isNull()
).count()
if bad_numeric > 0:
    raise ValueError(f"O02-R03/R06: {bad_numeric} non-void claim lines have unparseable or missing numeric values")

# Source-grain validation: claim_id + line_number unique among remaining lines
dup_lines = (
    lines.withColumn("line_number_t", F.trim(F.col("line_number")))
    .groupBy("claim_id", "line_number_t").count().filter(F.col("count") > 1).count()
)
if dup_lines > 0:
    raise ValueError(f"S04 grain violated: {dup_lines} duplicate (claim_id, line_number) among non-void lines")

# COMMAND ----------

# O02-R06: line rule checked on each line before aggregation
expected_billed = F.round(F.col("quantity_d") * F.col("unit_price_d"), 2)  # HALF_UP on decimals
lines = lines.withColumn(
    "is_exception",
    (F.col("quantity_d") <= F.lit(0))
    | (F.col("paid_amount_d") > F.col("billed_amount_d"))
    | (F.col("billed_amount_d") != expected_billed),
)

# O02-R02 / O02-R03: aggregate lines to one row per claim BEFORE joining the header
line_agg = lines.groupBy("claim_id").agg(
    F.count(F.lit(1)).alias("line_count_a"),
    F.sum("billed_amount_d").alias("billed_sum"),
    F.sum("paid_amount_d").alias("paid_sum"),
    F.sum(F.when(F.col("is_exception"), F.lit(1)).otherwise(F.lit(0))).alias("exc_count"),
)

# COMMAND ----------

# Left join header -> aggregated lines (one-to-one after aggregation)
joined = claims.join(line_agg, on="claim_id", how="left")

zero_amt = F.lit(0).cast(DecimalType(12, 2))
result = (
    joined
    .withColumn("line_count", F.coalesce(F.col("line_count_a"), F.lit(0)).cast(IntegerType()))
    .withColumn("billed_amount_total", F.coalesce(F.col("billed_sum").cast(DecimalType(12, 2)), zero_amt))
    .withColumn("paid_amount_total", F.coalesce(F.col("paid_sum").cast(DecimalType(12, 2)), zero_amt))
)
result = (
    result
    # O02-R04 (may be negative)
    .withColumn("outstanding_amount",
                (F.col("billed_amount_total") - F.col("paid_amount_total")).cast(DecimalType(12, 2)))
    # O02-R05 (flag, never correct)
    .withColumn("reconciliation_status",
                F.when(F.col("header_billed_total") == F.col("billed_amount_total"), F.lit("BALANCED"))
                 .otherwise(F.lit("MISMATCH")))
    # O02-R06
    .withColumn("exception_line_count", F.coalesce(F.col("exc_count"), F.lit(0)).cast(IntegerType()))
    .withColumn("has_line_exception",
                F.when(F.col("exception_line_count") > 0, F.lit("Y")).otherwise(F.lit("N")))
    .withColumn("_run_id", F.lit(run_id))
    .withColumn("_dev_revision_sha", F.lit(dev_revision_sha))
    .select(
        F.col("claim_id").cast(StringType()).alias("claim_id"),
        F.col("encounter_id").cast(StringType()).alias("encounter_id"),
        F.col("payer_code").cast(StringType()).alias("payer_code"),
        F.col("claim_status").cast(StringType()).alias("claim_status"),
        "line_count",
        "billed_amount_total",
        "paid_amount_total",
        "outstanding_amount",
        "header_billed_total",
        "reconciliation_status",
        "exception_line_count",
        "has_line_exception",
        F.col("currency_code").cast(StringType()).alias("currency_code"),
        "_run_id",
        "_dev_revision_sha",
    )
)

# COMMAND ----------

# Target validations: grain, required fields, declared lengths
n_claims = claims.count()
n_rows = result.count()
n_keys = result.select("claim_id").distinct().count()
if n_rows != n_claims or n_keys != n_rows:
    raise ValueError(f"Grain violated: rows={n_rows}, distinct claim_id={n_keys}, non-void claims={n_claims}")

required_cols = ["claim_id", "payer_code", "claim_status", "line_count", "billed_amount_total",
                 "paid_amount_total", "outstanding_amount", "header_billed_total",
                 "reconciliation_status", "exception_line_count", "has_line_exception", "currency_code"]
null_cond = None
for c in required_cols:
    cond = F.col(c).isNull() | (F.col(c).cast(StringType()) == F.lit(""))
    null_cond = cond if null_cond is None else (null_cond | cond)
n_null_required = result.filter(null_cond).count()
if n_null_required > 0:
    raise ValueError(f"Required-field check failed on {n_null_required} rows")

length_rules = {"claim_id": 12, "encounter_id": 12, "payer_code": 6, "claim_status": 8,
                "reconciliation_status": 8, "has_line_exception": 1, "currency_code": 3}
len_cond = None
for c, n in length_rules.items():
    cond = F.length(F.col(c)) > F.lit(n)
    len_cond = cond if len_cond is None else (len_cond | cond)
n_len_bad = result.filter(len_cond).count()
if n_len_bad > 0:
    raise ValueError(f"Declared length exceeded on {n_len_bad} rows")

# COMMAND ----------

# Idempotent write: create target in the run's curated schema, then MERGE on claim_id
spark.sql(
    f"""CREATE TABLE IF NOT EXISTS {curated_schema}.curated_claim_reconciliation (
        claim_id STRING,
        encounter_id STRING,
        payer_code STRING,
        claim_status STRING,
        line_count INT,
        billed_amount_total DECIMAL(12,2),
        paid_amount_total DECIMAL(12,2),
        outstanding_amount DECIMAL(12,2),
        header_billed_total DECIMAL(12,2),
        reconciliation_status STRING,
        exception_line_count INT,
        has_line_exception STRING,
        currency_code STRING,
        _run_id STRING,
        _dev_revision_sha STRING
    ) USING DELTA"""
)

result.createOrReplaceTempView("o02_claim_reconciliation_src")

spark.sql(
    f"""MERGE INTO {curated_schema}.curated_claim_reconciliation AS t
    USING o02_claim_reconciliation_src AS s
    ON t.claim_id = s.claim_id
    WHEN MATCHED THEN UPDATE SET
        t.encounter_id = s.encounter_id,
        t.payer_code = s.payer_code,
        t.claim_status = s.claim_status,
        t.line_count = s.line_count,
        t.billed_amount_total = s.billed_amount_total,
        t.paid_amount_total = s.paid_amount_total,
        t.outstanding_amount = s.outstanding_amount,
        t.header_billed_total = s.header_billed_total,
        t.reconciliation_status = s.reconciliation_status,
        t.exception_line_count = s.exception_line_count,
        t.has_line_exception = s.has_line_exception,
        t.currency_code = s.currency_code,
        t._run_id = s._run_id,
        t._dev_revision_sha = s._dev_revision_sha
    WHEN NOT MATCHED THEN INSERT (
        claim_id, encounter_id, payer_code, claim_status, line_count, billed_amount_total,
        paid_amount_total, outstanding_amount, header_billed_total, reconciliation_status,
        exception_line_count, has_line_exception, currency_code, _run_id, _dev_revision_sha
    ) VALUES (
        s.claim_id, s.encounter_id, s.payer_code, s.claim_status, s.line_count, s.billed_amount_total,
        s.paid_amount_total, s.outstanding_amount, s.header_billed_total, s.reconciliation_status,
        s.exception_line_count, s.has_line_exception, s.currency_code, s._run_id, s._dev_revision_sha
    )"""
)

# COMMAND ----------

target_count = spark.table(f"{curated_schema}.curated_claim_reconciliation").count()
mismatch_count = result.filter(F.col("reconciliation_status") == "MISMATCH").count()
exception_claims = result.filter(F.col("has_line_exception") == "Y").count()

dbutils.notebook.exit(json.dumps({
    "status": "succeeded",
    "object_id": object_id,
    "run_id": run_id,
    "target_table": "curated_claim_reconciliation",
    "source_rows": n_rows,
    "target_rows": target_count,
    "mismatch_claims": mismatch_count,
    "claims_with_line_exceptions": exception_claims,
    "dev_revision_sha": dev_revision_sha,
}))
