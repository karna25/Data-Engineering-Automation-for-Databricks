# Databricks notebook source
# QA notebook for O01 Curated Encounter (curated_encounter).
# Independent from Development: every expected value is derived from the DOMD contract and Bronze.
# Read-only: Bronze and curated are accessed through session temporary views only.

import json
import hashlib
import datetime
from pyspark.sql import functions as F
from pyspark.sql import types as T

# COMMAND ----------

run_id = dbutils.widgets.get("run_id").strip()
object_id = dbutils.widgets.get("object_id").strip()
bronze_schema = dbutils.widgets.get("bronze_schema").strip()
curated_schema = dbutils.widgets.get("curated_schema").strip()
qa_revision_sha = dbutils.widgets.get("qa_revision_sha").strip()
evidence_path = dbutils.widgets.get("evidence_path").strip()

started_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
SAMPLE_LIMIT = 20

assertions = []


def record(aid, desc, ref, expected, observed, status, sample=None, count=0, grain="target"):
    assertions.append({
        "assertion_id": aid,
        "description": desc,
        "rule_ref": ref,
        "grain": grain,
        "expected": str(expected),
        "observed": str(observed),
        "status": status,
        "offending_keys_sample": [("" if s is None else str(s)) for s in (sample or [])][:SAMPLE_LIMIT],
        "offending_count": int(count),
        "sample_limit": SAMPLE_LIMIT,
    })


def run(aid, desc, ref, fn, grain="target"):
    try:
        expected, observed, status, sample, count = fn()
    except Exception as e:  # assertion could not be evaluated -> error, never pass
        record(aid, desc, ref, "evaluable assertion",
               "error: " + type(e).__name__ + ": " + str(e)[:400], "error", [], 0, grain)
        return
    record(aid, desc, ref, expected, observed, status, sample, count, grain)


def offend(df, key_col):
    n = df.count()
    sample = [r[0] for r in df.select(key_col).limit(SAMPLE_LIMIT).collect()]
    return n, sample


def zero_result(df, key_col, what):
    n, sample = offend(df, key_col)
    return ("0 " + what, str(n) + " " + what, "pass" if n == 0 else "fail", sample, n)

# COMMAND ----------

# Session temp views over the real Bronze tables (S01 patients, S02 encounters).
spark.table(f"{bronze_schema}.encounters").createOrReplaceTempView("qa_o01_bronze_encounters")
spark.table(f"{bronze_schema}.patients").createOrReplaceTempView("qa_o01_bronze_patients")
enc_raw = spark.table("qa_o01_bronze_encounters")
pat_raw = spark.table("qa_o01_bronze_patients")

cur = None
cur_load_error = None
try:
    spark.table(f"{curated_schema}.curated_encounter").createOrReplaceTempView("qa_o01_curated_encounter")
    cur = spark.table("qa_o01_curated_encounter")
except Exception as e:
    cur_load_error = type(e).__name__ + ": " + str(e)[:300]


def need_cur(*cols):
    if cur is None:
        raise RuntimeError("curated table unavailable: " + str(cur_load_error))
    missing = [c for c in cols if c not in cur.columns]
    if missing:
        raise RuntimeError("curated column(s) missing: " + ", ".join(missing))
    return cur

# COMMAND ----------

# Independent expected model derived from DOMD (O01-R01..R09, Joins row 2).
# O01-R01 rule text: exclude encounters with is_deleted = 'Y' (null/blank is_deleted is kept).
enc_deleted_flag = F.coalesce(F.col("is_deleted"), F.lit("")) == F.lit("Y")
pat_deleted_flag = F.coalesce(F.col("is_deleted"), F.lit("")) == F.lit("Y")

date_expr_enc = "to_date(try_to_timestamp(nullif(trim(encounter_date), ''), 'yyyy-MM-dd'))"
date_expr_dis = "to_date(try_to_timestamp(nullif(trim(discharge_date), ''), 'yyyy-MM-dd'))"
date_expr_birth = "to_date(try_to_timestamp(nullif(trim(birth_date), ''), 'yyyy-MM-dd'))"

enc_kept = enc_raw.where(~enc_deleted_flag).select(
    F.trim(F.col("encounter_id")).alias("encounter_id"),
    F.col("patient_id").alias("raw_patient_id"),
    F.trim(F.col("patient_id")).alias("join_pid"),
    F.when(F.trim(F.col("patient_id")) == F.lit(""), F.lit(None).cast("string"))
     .otherwise(F.trim(F.col("patient_id"))).alias("x_patient_id"),
    F.concat(F.trim(F.col("facility_code")), F.lit(":"), F.trim(F.col("encounter_id"))).alias("x_encounter_key"),
    F.col("encounter_date").alias("raw_encounter_date"),
    F.expr(date_expr_enc).alias("x_encounter_date"),
    F.expr(date_expr_dis).alias("x_discharge_date"),
    F.upper(F.trim(F.col("encounter_type_code"))).alias("norm_type"),
    F.col("chief_complaint").alias("x_chief_complaint"),
)

pat_live = pat_raw.where(~pat_deleted_flag).select(
    F.col("patient_id").alias("p_patient_id"),
    F.concat(F.col("last_name"), F.lit(", "), F.col("first_name")).alias("p_full_name"),
    F.expr(date_expr_birth).alias("p_birth_date"),
)
pat_deleted_ids = pat_raw.where(pat_deleted_flag).select(F.col("patient_id").alias("d_patient_id")).distinct()

j = enc_kept.join(pat_live, enc_kept["join_pid"] == pat_live["p_patient_id"], "left")

matched = F.col("p_patient_id").isNotNull()
e_d = F.col("x_encounter_date")
b_d = F.col("p_birth_date")
before_bday = (F.month(e_d) < F.month(b_d)) | ((F.month(e_d) == F.month(b_d)) & (F.dayofmonth(e_d) < F.dayofmonth(b_d)))
x_type = F.when(F.col("norm_type").isin("IP", "OP", "ER"), F.col("norm_type")).otherwise(F.lit("UNK"))

exp = j.select(
    "encounter_id", "raw_patient_id", "join_pid", "x_patient_id", "x_encounter_key",
    "raw_encounter_date", "x_encounter_date", "x_discharge_date", "x_chief_complaint", "p_birth_date",
    F.when(matched, F.lit("Y")).otherwise(F.lit("N")).alias("x_patient_match_flag"),
    F.when(matched, F.col("p_full_name")).otherwise(F.lit(None).cast("string")).alias("x_patient_full_name"),
    F.when(matched & b_d.isNotNull() & e_d.isNotNull(),
           (F.year(e_d) - F.year(b_d) - F.when(before_bday, F.lit(1)).otherwise(F.lit(0))).cast("int"))
     .otherwise(F.lit(None).cast("int")).alias("x_patient_age_years"),
    x_type.alias("x_encounter_type_code"),
    F.when(x_type == F.lit("IP"), F.lit("Y")).otherwise(F.lit("N")).alias("x_is_inpatient"),
    F.when((x_type == F.lit("IP")) & F.col("x_discharge_date").isNotNull() & e_d.isNotNull(),
           F.datediff(F.col("x_discharge_date"), e_d).cast("int"))
     .otherwise(F.lit(None).cast("int")).alias("x_length_of_stay_days"),
    F.lit("SYNTH_EHR").alias("x_source_system"),
)
exp.createOrReplaceTempView("qa_o01_expected")
exp = spark.table("qa_o01_expected")

exp_dupe_ids = exp.groupBy("encounter_id").count().where(F.col("count") > 1).select("encounter_id")
exp_u = exp.join(exp_dupe_ids, "encounter_id", "left_anti")


def cmp_frame():
    c = need_cur("encounter_id")
    c_nn = c.where(F.col("encounter_id").isNotNull())
    c_dupes = c_nn.groupBy("encounter_id").count().where(F.col("count") > 1).select("encounter_id")
    c_u = c_nn.join(c_dupes, "encounter_id", "left_anti")
    c_ren = c_u.select([F.col(n).alias("c_" + n) for n in c_u.columns])
    return exp_u.join(c_ren, exp_u["encounter_id"] == c_ren["c_encounter_id"], "inner")

# COMMAND ----------

# Source-grain preconditions (Bronze).

def a_src_key_unique():
    n, sample = offend(exp_dupe_ids, "encounter_id")
    status = "pass" if n == 0 else "error"
    return ("0 duplicate trimmed encounter_id among non-deleted Bronze encounters (and many-to-one patient join)",
            str(n) + " duplicated keys; these keys are excluded from value comparisons", status, sample, n)


run("O01-A00", "Source grain: non-deleted Bronze encounters are unique on trimmed encounter_id after the patient join",
    "O01-R01", a_src_key_unique, grain="source")


def a_join_card():
    d = pat_live.groupBy("p_patient_id").count().where(F.col("count") > 1)
    n, sample = offend(d, "p_patient_id")
    return ("0 duplicated non-deleted patient_id (many-to-one)", str(n) + " duplicated patient_id",
            "pass" if n == 0 else "fail", sample, n)


run("O01-A01", "Join cardinality: non-deleted patients are unique on patient_id (encounters->patients many-to-one)",
    "O01-R04", a_join_card, grain="source")


def a_src_dates():
    bad = exp.where(F.col("x_encounter_date").isNull())
    return zero_result(bad, "encounter_id", "non-deleted encounters with missing/unparseable yyyy-MM-dd encounter_date")


run("O01-A02", "Source grain: encounter_date (required) parses as yyyy-MM-dd for every non-deleted encounter",
    "O01-R01", a_src_dates, grain="source")

# COMMAND ----------

# Grain, key, completeness (O01-R01, QS-01).

def a_null_key():
    c = need_cur("encounter_id")
    bad = c.where(F.col("encounter_id").isNull()).select(F.lit("<null>").alias("k"))
    return zero_result(bad, "k", "rows with null encounter_id")


run("O01-A10", "encounter_id is never null", "O01-R01", a_null_key)


def a_dup_key():
    c = need_cur("encounter_id")
    d = c.where(F.col("encounter_id").isNotNull()).groupBy("encounter_id").count().where(F.col("count") > 1)
    return zero_result(d, "encounter_id", "duplicated encounter_id values")


run("O01-A11", "encounter_id is unique (one row per encounter_id)", "O01-R01", a_dup_key)


def a_trimmed_key():
    c = need_cur("encounter_id")
    bad = c.where(F.col("encounter_id") != F.trim(F.col("encounter_id")))
    return zero_result(bad, "encounter_id", "encounter_id values with surrounding spaces")


run("O01-A12", "encounter_id is trimmed", "O01-R01", a_trimmed_key)


def a_missing():
    c = need_cur("encounter_id")
    miss = exp.select("encounter_id").distinct().join(c.select("encounter_id"), "encounter_id", "left_anti")
    return zero_result(miss, "encounter_id", "non-deleted Bronze encounters missing from curated")


run("O01-A13", "Completeness: every non-deleted Bronze encounter is present in curated", "O01-R01", a_missing)


def a_extra():
    c = need_cur("encounter_id")
    extra = c.select("encounter_id").join(exp.select("encounter_id").distinct(), "encounter_id", "left_anti")
    return zero_result(extra, "encounter_id", "curated rows without a non-deleted Bronze encounter")


run("O01-A14", "Completeness: curated contains no rows beyond non-deleted Bronze encounters", "O01-R01", a_extra)


def a_deleted_excluded():
    c = need_cur("encounter_id")
    deleted_ids = enc_raw.where(enc_deleted_flag).select(F.trim(F.col("encounter_id")).alias("encounter_id")).distinct()
    deleted_only = deleted_ids.join(exp.select("encounter_id").distinct(), "encounter_id", "left_anti")
    bad = c.select("encounter_id").join(deleted_only, "encounter_id", "inner")
    return zero_result(bad, "encounter_id", "soft-deleted encounters present in curated")


run("O01-A15", "Encounters with is_deleted = 'Y' are excluded", "O01-R01", a_deleted_excluded)


def a_rowcount():
    c = need_cur("encounter_id")
    e_n = exp.select("encounter_id").distinct().count()
    c_n = c.count()
    return (str(e_n) + " rows", str(c_n) + " rows", "pass" if e_n == c_n else "fail", [], abs(e_n - c_n))


run("O01-A16", "QS-01: curated row count equals number of distinct non-deleted encounters", "O01-R01", a_rowcount)

# COMMAND ----------

# Data types, required fields, lengths, uniqueness (Mappings sheet).

TYPE_RULES = [
    ("encounter_id", T.StringType, "string", "O01-R01"),
    ("encounter_key", T.StringType, "string", "O01-R02"),
    ("patient_id", T.StringType, "string", "O01-R03"),
    ("patient_full_name", T.StringType, "string", "O01-R04"),
    ("patient_age_years", T.IntegerType, "integer", "O01-R05"),
    ("encounter_date", T.DateType, "date", "O01-R01"),
    ("encounter_type_code", T.StringType, "string", "O01-R06"),
    ("is_inpatient", T.StringType, "string", "O01-R06"),
    ("length_of_stay_days", T.IntegerType, "integer", "O01-R07"),
    ("patient_match_flag", T.StringType, "string", "O01-R04"),
    ("chief_complaint", T.StringType, "string", "O01-R08"),
    ("source_system", T.StringType, "string", "O01-R09"),
]

for idx, (col_name, typ, typ_label, ref) in enumerate(TYPE_RULES):
    def _f(col_name=col_name, typ=typ, typ_label=typ_label):
        c = need_cur(col_name)
        actual = c.schema[col_name].dataType
        ok = isinstance(actual, typ)
        return (typ_label, actual.simpleString(), "pass" if ok else "fail", [] if ok else [col_name], 0 if ok else 1)
    run("O01-A2" + str(idx).zfill(2), "Data type of " + col_name + " is " + typ_label, ref, _f)

REQUIRED = [
    ("encounter_key", "O01-R02"), ("encounter_date", "O01-R01"), ("encounter_type_code", "O01-R06"),
    ("is_inpatient", "O01-R06"), ("patient_match_flag", "O01-R04"), ("source_system", "O01-R09"),
]
for idx, (col_name, ref) in enumerate(REQUIRED):
    def _f(col_name=col_name):
        c = need_cur("encounter_id", col_name)
        bad = c.where(F.col(col_name).isNull())
        return zero_result(bad, "encounter_id", "rows with null " + col_name)
    run("O01-A3" + str(idx).zfill(2), "Required field " + col_name + " is never null", ref, _f)

LENGTHS = [
    ("encounter_id", 12, "O01-R01"), ("encounter_key", 20, "O01-R02"), ("patient_id", 5, "O01-R03"),
    ("patient_full_name", 80, "O01-R04"), ("encounter_type_code", 3, "O01-R06"), ("is_inpatient", 1, "O01-R06"),
    ("patient_match_flag", 1, "O01-R04"), ("chief_complaint", 200, "O01-R08"), ("source_system", 10, "O01-R09"),
]
for idx, (col_name, max_len, ref) in enumerate(LENGTHS):
    def _f(col_name=col_name, max_len=max_len):
        c = need_cur("encounter_id", col_name)
        bad = c.where(F.length(F.col(col_name).cast("string")) > max_len)
        return zero_result(bad, "encounter_id", "rows where " + col_name + " exceeds length " + str(max_len))
    run("O01-A4" + str(idx).zfill(2), "Length of " + col_name + " <= " + str(max_len), ref, _f)


def a_key_unique():
    c = need_cur("encounter_key")
    d = c.where(F.col("encounter_key").isNotNull()).groupBy("encounter_key").count().where(F.col("count") > 1)
    return zero_result(d, "encounter_key", "duplicated encounter_key values")


run("O01-A50", "encounter_key is unique", "O01-R02", a_key_unique)

# COMMAND ----------

# Value derivations: curated vs independently derived expected, per encounter_id (target grain).

VALUE_RULES = [
    ("O01-A60", "encounter_key = trim(facility_code) + ':' + trim(encounter_id)", "O01-R02", "encounter_key", "x_encounter_key"),
    ("O01-A61", "patient_id = trimmed encounters.patient_id, blank -> null", "O01-R03", "patient_id", "x_patient_id"),
    ("O01-A62", "patient_full_name = 'last_name, first_name' of matched non-deleted patient, else null", "O01-R04", "patient_full_name", "x_patient_full_name"),
    ("O01-A63", "patient_match_flag = Y when a non-deleted patient matched, else N", "O01-R04", "patient_match_flag", "x_patient_match_flag"),
    ("O01-A64", "patient_age_years = whole years birth_date -> encounter_date (29 Feb reached only on 29 Feb); null when unmatched", "O01-R05", "patient_age_years", "x_patient_age_years"),
    ("O01-A65", "encounter_date = Bronze encounter_date cast from yyyy-MM-dd", "O01-R01", "encounter_date", "x_encounter_date"),
    ("O01-A66", "encounter_type_code = upper(trim(code)); not IP/OP/ER -> UNK", "O01-R06", "encounter_type_code", "x_encounter_type_code"),
    ("O01-A67", "is_inpatient = Y only when normalized type is IP", "O01-R06", "is_inpatient", "x_is_inpatient"),
    ("O01-A68", "length_of_stay_days = discharge_date - encounter_date for IP with discharge date, else null", "O01-R07", "length_of_stay_days", "x_length_of_stay_days"),
    ("O01-A69", "chief_complaint copied exactly as received", "O01-R08", "chief_complaint", "x_chief_complaint"),
    ("O01-A70", "source_system is always 'SYNTH_EHR'", "O01-R09", "source_system", "x_source_system"),
]

for aid, desc, ref, tgt, xcol in VALUE_RULES:
    def _f(tgt=tgt, xcol=xcol):
        need_cur("encounter_id", tgt)
        cf = cmp_frame()
        bad = cf.where(~F.col("c_" + tgt).eqNullSafe(F.col(xcol)))
        return zero_result(bad, "encounter_id", "rows where " + tgt + " differs from the contract derivation")
    run(aid, desc, ref, _f)

# COMMAND ----------

# QA scenarios (QA_Scenarios sheet).

def a_qs02():
    need_cur("encounter_id", "patient_id", "patient_match_flag", "patient_full_name")
    cf = cmp_frame()
    sub = cf.where((F.col("raw_patient_id") != F.col("join_pid")) & (F.col("join_pid") != F.lit(""))
                   & (F.col("x_patient_match_flag") == F.lit("Y")))
    n_sub = sub.count()
    if n_sub == 0:
        return ("at least one padded patient_id that matches a live patient", "no such rows in Bronze", "skipped", [], 0)
    bad = sub.where((F.col("c_patient_match_flag") != F.lit("Y"))
                    | ~F.col("c_patient_id").eqNullSafe(F.col("x_patient_id"))
                    | ~F.col("c_patient_full_name").eqNullSafe(F.col("x_patient_full_name")))
    n, sample = offend(bad, "encounter_id")
    return ("0 of " + str(n_sub) + " padded-id encounters unmatched", str(n) + " failing",
            "pass" if n == 0 else "fail", sample, n)


run("O01-A80", "QS-02: encounters whose patient_id has surrounding spaces still match their patient",
    "O01-R03, O01-R04", a_qs02)


def a_qs03():
    need_cur("encounter_id", "patient_match_flag", "patient_full_name", "patient_age_years")
    cf = cmp_frame()
    sub = cf.where(F.col("x_patient_match_flag") == F.lit("N"))
    n_sub = sub.count()
    if n_sub == 0:
        return ("at least one unknown/blank/deleted-patient encounter", "no such rows in Bronze", "skipped", [], 0)
    bad = sub.where((F.col("c_patient_match_flag") != F.lit("N")) | F.col("c_patient_match_flag").isNull()
                    | F.col("c_patient_full_name").isNotNull() | F.col("c_patient_age_years").isNotNull())
    n, sample = offend(bad, "encounter_id")
    n_del = sub.join(pat_deleted_ids, sub["join_pid"] == pat_deleted_ids["d_patient_id"], "inner").count()
    n_blank = sub.where(F.col("x_patient_id").isNull()).count()
    return ("0 of " + str(n_sub) + " unmatched encounters with patient fields or flag != N",
            str(n) + " failing (subset: " + str(n_blank) + " blank, " + str(n_del) + " deleted-patient)",
            "pass" if n == 0 else "fail", sample, n)


run("O01-A81", "QS-03: unknown, blank or soft-deleted patients kept with null patient fields and flag N",
    "O01-R04", a_qs03)


def a_qs04():
    need_cur("encounter_id", "patient_age_years")
    cf = cmp_frame()
    sub = cf.where((F.col("x_patient_match_flag") == F.lit("Y")) & F.col("p_birth_date").isNotNull()
                   & F.col("x_encounter_date").isNotNull()
                   & ((F.month("x_encounter_date") == F.month("p_birth_date"))
                      | ((F.month("p_birth_date") == 2) & (F.dayofmonth("p_birth_date") == 29))))
    n_sub = sub.count()
    if n_sub == 0:
        return ("at least one encounter in the birthday month or with a 29 Feb birthday", "no such rows", "skipped", [], 0)
    bad = sub.where(~F.col("c_patient_age_years").eqNullSafe(F.col("x_patient_age_years")))
    n, sample = offend(bad, "encounter_id")
    return ("0 of " + str(n_sub) + " birthday-boundary ages wrong", str(n) + " failing",
            "pass" if n == 0 else "fail", sample, n)


run("O01-A82", "QS-04: ages around birthdays (incl. 29 February) follow the whole-year rule", "O01-R05", a_qs04)


def a_qs05_los_scope():
    need_cur("encounter_id", "length_of_stay_days")
    cf = cmp_frame()
    bad = cf.where(((F.col("x_encounter_type_code") != F.lit("IP")) | F.col("x_discharge_date").isNull())
                   & F.col("c_length_of_stay_days").isNotNull())
    return zero_result(bad, "encounter_id", "non-IP or undischarged encounters with a length of stay")


run("O01-A83", "QS-05: length_of_stay_days is null unless normalized type is IP and discharge_date present",
    "O01-R07", a_qs05_los_scope)


def a_qs05_same_day():
    need_cur("encounter_id", "length_of_stay_days")
    cf = cmp_frame()
    sub = cf.where((F.col("x_encounter_type_code") == F.lit("IP")) & F.col("x_discharge_date").isNotNull()
                   & (F.col("x_discharge_date") == F.col("x_encounter_date")))
    n_sub = sub.count()
    if n_sub == 0:
        return ("at least one same-day IP discharge", "no such rows", "skipped", [], 0)
    bad = sub.where(~F.col("c_length_of_stay_days").eqNullSafe(F.lit(0)))
    n, sample = offend(bad, "encounter_id")
    return ("0 of " + str(n_sub) + " same-day IP discharges with LOS != 0", str(n) + " failing",
            "pass" if n == 0 else "fail", sample, n)


run("O01-A84", "QS-05: same-day inpatient discharge has length_of_stay_days = 0", "O01-R07", a_qs05_same_day)


def a_qs05_domain():
    need_cur("encounter_id", "encounter_type_code", "is_inpatient")
    c = need_cur("encounter_id", "encounter_type_code", "is_inpatient")
    bad = c.where(~F.coalesce(F.col("encounter_type_code").isin("IP", "OP", "ER", "UNK"), F.lit(False))
                  | ~F.coalesce(F.col("is_inpatient").isin("Y", "N"), F.lit(False))
                  | ((F.col("is_inpatient") == F.lit("Y")) != (F.col("encounter_type_code") == F.lit("IP"))))
    return zero_result(bad, "encounter_id", "rows with type outside IP/OP/ER/UNK, is_inpatient outside Y/N, or inconsistent")


run("O01-A85", "QS-05: encounter_type_code in {IP,OP,ER,UNK}; is_inpatient Y iff IP", "O01-R06", a_qs05_domain)


def a_flag_domain():
    c = need_cur("encounter_id", "patient_match_flag", "patient_full_name", "patient_age_years")
    bad = c.where(~F.coalesce(F.col("patient_match_flag").isin("Y", "N"), F.lit(False))
                  | ((F.col("patient_match_flag") == F.lit("N"))
                     & (F.col("patient_full_name").isNotNull() | F.col("patient_age_years").isNotNull())))
    return zero_result(bad, "encounter_id", "rows with invalid flag or patient fields populated for flag N")


run("O01-A86", "patient_match_flag in {Y,N}; patient fields null when N", "O01-R04, O01-R05", a_flag_domain)

# COMMAND ----------

# Evidence file and exit summary.

counts = {"pass": 0, "fail": 0, "error": 0, "skipped": 0}
for a in assertions:
    counts[a["status"]] = counts.get(a["status"], 0) + 1

if counts["fail"] > 0:
    verdict = "fail"
elif counts["error"] > 0:
    verdict = "error"
elif counts["pass"] > 0:
    verdict = "pass"
else:
    verdict = "error"

finished_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
evidence = {
    "schema_version": "1.0",
    "run_id": run_id,
    "object_id": object_id,
    "qa_revision_hash": qa_revision_sha,
    "target_table": "curated_encounter",
    "started_at": started_at,
    "finished_at": finished_at,
    "assertions": assertions,
    "summary": {"pass": counts["pass"], "fail": counts["fail"], "error": counts["error"],
                "skipped": counts["skipped"], "verdict": verdict},
}
evidence_text = json.dumps(evidence, ensure_ascii=True, sort_keys=True, indent=2)
evidence_sha256 = hashlib.sha256(evidence_text.encode("utf-8")).hexdigest()
dbutils.fs.put(evidence_path, evidence_text, True)

summary = {
    "schema_version": "1.0",
    "run_id": run_id,
    "object_id": object_id,
    "qa_revision_hash": qa_revision_sha,
    "counts": counts,
    "verdict": verdict,
    "evidence_path": evidence_path,
    "evidence_sha256": evidence_sha256,
}
summary_text = json.dumps(summary, ensure_ascii=True, sort_keys=True)
if len(summary_text.encode("utf-8")) > 4096:
    summary = {k: summary[k] for k in ["schema_version", "run_id", "object_id", "counts", "verdict", "evidence_sha256"]}
    summary_text = json.dumps(summary, ensure_ascii=True, sort_keys=True)
dbutils.notebook.exit(summary_text)
