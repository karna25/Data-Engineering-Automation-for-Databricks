# Databricks notebook source
# O01 Curated Encounter - Development notebook
# Contract: object_contract:O01 (rules O01-R01 .. O01-R09)
# Target: <curated_schema>.curated_encounter, grain one row per encounter_id, MERGE on encounter_id.

import hashlib
import json

from delta.tables import DeltaTable
from pyspark.sql import functions as F

# COMMAND ----------

run_id = dbutils.widgets.get("run_id").strip()
object_id = dbutils.widgets.get("object_id").strip()
bronze_schema = dbutils.widgets.get("bronze_schema").strip()
curated_schema = dbutils.widgets.get("curated_schema").strip()

if object_id != "O01":
    raise ValueError("This notebook implements object O01 only; got " + object_id)

# Development revision hash: taken from an optional job parameter when supplied,
# otherwise a deterministic hash of this notebook's logic version label.
DEV_LOGIC_VERSION = "O01-dev-r1:R01-R09"
try:
    dev_revision_sha = dbutils.widgets.get("dev_revision_sha").strip()
except Exception:
    dev_revision_sha = ""
if not dev_revision_sha:
    dev_revision_sha = hashlib.sha256(DEV_LOGIC_VERSION.encode("utf-8")).hexdigest()

# COMMAND ----------

# Read Bronze (all raw strings)
enc_raw = spark.table(f"{bronze_schema}.encounters")
pat_raw = spark.table(f"{bronze_schema}.patients")

# COMMAND ----------

# Source-grain filters and validations (before any join)

# O01-R01: exclude soft-deleted encounters (is_deleted = 'Y'); null is_deleted is kept.
enc = enc_raw.filter(F.coalesce(F.col("is_deleted"), F.lit("")) != F.lit("Y"))

enc = (
    enc.withColumn("encounter_id_t", F.trim(F.col("encounter_id")))
    .withColumn("facility_code_t", F.trim(F.col("facility_code")))
    # O01-R03: trim, blank -> null
    .withColumn(
        "patient_id_t",
        F.when(F.trim(F.col("patient_id")) == "", F.lit(None).cast("string")).otherwise(F.trim(F.col("patient_id"))),
    )
    .withColumn("encounter_date_d", F.expr("try_to_date(encounter_date, 'yyyy-MM-dd')"))
    .withColumn(
        "discharge_date_d",
        F.when(
            F.col("discharge_date").isNull() | (F.trim(F.col("discharge_date")) == ""),
            F.lit(None).cast("date"),
        ).otherwise(F.expr("try_to_date(trim(discharge_date), 'yyyy-MM-dd')")),
    )
)

# O01-R01: encounter_id never null/blank
null_ids = enc.filter(F.col("encounter_id_t").isNull() | (F.col("encounter_id_t") == "")).count()
if null_ids > 0:
    raise ValueError(f"O01-R01 violated: {null_ids} non-deleted encounters with null/blank encounter_id")

# O01-R01: encounter_id unique at source grain (no dedup rule in contract -> fail visibly)
dup_ids = enc.groupBy("encounter_id_t").count().filter(F.col("count") > 1).count()
if dup_ids > 0:
    raise ValueError(f"O01-R01 violated: {dup_ids} encounter_id values occur more than once among non-deleted encounters")

# encounter_date is required and must be yyyy-MM-dd
bad_dates = enc.filter(F.col("encounter_date_d").isNull()).count()
if bad_dates > 0:
    raise ValueError(f"encounter_date required: {bad_dates} encounters have a missing or unparseable encounter_date")

# discharge_date present but unparseable -> fail visibly rather than silently nulling
bad_discharge = enc.filter(
    F.col("discharge_date").isNotNull()
    & (F.trim(F.col("discharge_date")) != "")
    & F.col("discharge_date_d").isNull()
).count()
if bad_discharge > 0:
    raise ValueError(f"discharge_date unparseable on {bad_discharge} encounters")

# O01-R02: encounter_key required -> facility_code must be present
bad_fac = enc.filter(F.col("facility_code_t").isNull() | (F.col("facility_code_t") == "")).count()
if bad_fac > 0:
    raise ValueError(f"O01-R02: {bad_fac} encounters have null/blank facility_code; encounter_key is required")

# COMMAND ----------

# Patient side: filter soft-deleted before joining (Joins row 2), check many-to-one
pat = (
    pat_raw.filter(F.coalesce(F.col("is_deleted"), F.lit("")) != F.lit("Y"))
    .select(
        F.col("patient_id").alias("p_patient_id"),
        F.col("first_name").alias("p_first_name"),
        F.col("last_name").alias("p_last_name"),
        F.expr("try_to_date(birth_date, 'yyyy-MM-dd')").alias("p_birth_date"),
    )
    .filter(F.col("p_patient_id").isNotNull())
)

dup_pat = pat.groupBy("p_patient_id").count().filter(F.col("count") > 1).count()
if dup_pat > 0:
    raise ValueError(f"Join encounters->patients expected many-to-one; {dup_pat} non-deleted patient_id values are duplicated")

# COMMAND ----------

# Left join: trim(encounters.patient_id) = patients.patient_id
enc_count = enc.count()
j = enc.join(pat, enc["patient_id_t"] == pat["p_patient_id"], "left")
if j.count() != enc_count:
    raise ValueError("Fan-out detected on encounters->patients join")

matched = F.col("p_patient_id").isNotNull()

type_norm = F.upper(F.trim(F.col("encounter_type_code")))
type_code = F.when(type_norm.isin("IP", "OP", "ER"), type_norm).otherwise(F.lit("UNK"))

# O01-R05: whole years; minus one if encounter (month, day) before birth (month, day)
enc_m = F.month(F.col("encounter_date_d"))
enc_d = F.dayofmonth(F.col("encounter_date_d"))
bth_m = F.month(F.col("p_birth_date"))
bth_d = F.dayofmonth(F.col("p_birth_date"))
before_bday = (enc_m < bth_m) | ((enc_m == bth_m) & (enc_d < bth_d))
age = (F.year(F.col("encounter_date_d")) - F.year(F.col("p_birth_date"))) - F.when(before_bday, F.lit(1)).otherwise(F.lit(0))

out = (
    j.withColumn("encounter_type_code_n", type_code)
    .select(
        F.col("encounter_id_t").alias("encounter_id"),  # O01-R01
        F.concat(F.col("facility_code_t"), F.lit(":"), F.col("encounter_id_t")).alias("encounter_key"),  # O01-R02
        F.col("patient_id_t").alias("patient_id"),  # O01-R03
        F.when(matched, F.concat(F.col("p_last_name"), F.lit(", "), F.col("p_first_name")))
        .otherwise(F.lit(None).cast("string"))
        .alias("patient_full_name"),  # O01-R04
        F.when(matched & F.col("p_birth_date").isNotNull(), age)
        .otherwise(F.lit(None))
        .cast("int")
        .alias("patient_age_years"),  # O01-R05
        F.col("encounter_date_d").alias("encounter_date"),  # O01-R01 mapping row 7
        F.col("encounter_type_code_n").alias("encounter_type_code"),  # O01-R06
        F.when(F.col("encounter_type_code_n") == "IP", F.lit("Y")).otherwise(F.lit("N")).alias("is_inpatient"),  # O01-R06
        F.when(
            (F.col("encounter_type_code_n") == "IP") & F.col("discharge_date_d").isNotNull(),
            F.datediff(F.col("discharge_date_d"), F.col("encounter_date_d")),
        )
        .otherwise(F.lit(None))
        .cast("int")
        .alias("length_of_stay_days"),  # O01-R07
        F.when(matched, F.lit("Y")).otherwise(F.lit("N")).alias("patient_match_flag"),  # O01-R04
        F.col("chief_complaint").alias("chief_complaint"),  # O01-R08 unchanged
        F.lit("SYNTH_EHR").alias("source_system"),  # O01-R09
        F.lit(run_id).alias("_run_id"),
        F.lit(dev_revision_sha).alias("_dev_revision_sha"),
    )
)

# Target-grain checks
out_count = out.count()
if out_count != out.select("encounter_id").distinct().count():
    raise ValueError("Target grain violated: duplicate encounter_id in output")
if out.filter(F.col("encounter_key").isNull()).count() > 0:
    raise ValueError("encounter_key null in output")

# Declared length checks (reported, not enforced as no rule defines handling)
length_warnings = {
    "encounter_id_gt_12": out.filter(F.length("encounter_id") > 12).count(),
    "encounter_key_gt_20": out.filter(F.length("encounter_key") > 20).count(),
    "patient_id_gt_5": out.filter(F.length("patient_id") > 5).count(),
    "patient_full_name_gt_80": out.filter(F.length("patient_full_name") > 80).count(),
    "chief_complaint_gt_200": out.filter(F.length("chief_complaint") > 200).count(),
}

# COMMAND ----------

spark.sql(
    f"""CREATE TABLE IF NOT EXISTS {curated_schema}.curated_encounter (
  encounter_id STRING NOT NULL,
  encounter_key STRING NOT NULL,
  patient_id STRING,
  patient_full_name STRING,
  patient_age_years INT,
  encounter_date DATE NOT NULL,
  encounter_type_code STRING NOT NULL,
  is_inpatient STRING NOT NULL,
  length_of_stay_days INT,
  patient_match_flag STRING NOT NULL,
  chief_complaint STRING,
  source_system STRING NOT NULL,
  _run_id STRING,
  _dev_revision_sha STRING
) USING DELTA"""
)

target = DeltaTable.forName(spark, f"{curated_schema}.curated_encounter")
(
    target.alias("t")
    .merge(out.alias("s"), "t.encounter_id = s.encounter_id")
    .whenMatchedUpdateAll()
    .whenNotMatchedInsertAll()
    .execute()
)

final_count = spark.table(f"{curated_schema}.curated_encounter").count()

# COMMAND ----------

dbutils.notebook.exit(
    json.dumps(
        {
            "status": "succeeded",
            "object_id": object_id,
            "run_id": run_id,
            "target_table": "curated_encounter",
            "source_rows_non_deleted": enc_count,
            "output_rows": out_count,
            "target_rows_after_merge": final_count,
            "length_warnings": length_warnings,
            "dev_revision_sha": dev_revision_sha,
        }
    )
)
