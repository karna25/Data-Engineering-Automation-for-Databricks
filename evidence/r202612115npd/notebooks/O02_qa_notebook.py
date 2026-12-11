# Databricks notebook source
# QA notebook for O02 - Curated Claim Reconciliation (independent of Development code)
# Contract: object_contract:O02:r202612115npd:r2 ; Rules O02-R01..O02-R06 ; Scenarios QS-06..QS-09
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

started_at = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
SAMPLE_LIMIT = 20
assertions = []


def record(aid, desc, rule, expected, observed, status, sample=None, count=0, grain="target"):
    assertions.append({
        "assertion_id": aid,
        "description": desc,
        "rule_ref": rule,
        "grain": grain,
        "expected": str(expected),
        "observed": str(observed),
        "status": status,
        "offending_keys_sample": (sample or [])[:SAMPLE_LIMIT],
        "offending_count": int(count),
        "sample_limit": SAMPLE_LIMIT,
    })


def run_check(aid, desc, rule, expected, fn, grain="target"):
    try:
        observed, status, sample, count = fn()
        record(aid, desc, rule, expected, observed, status, sample, count, grain)
    except Exception as exc:  # assertion could not be evaluated -> error, never pass
        record(aid, desc, rule, expected, "evaluation error: " + type(exc).__name__ + ": " + str(exc)[:300],
               "error", [], 0, grain)


def keys_of(df, cols):
    out = []
    for r in df.select(*cols).limit(SAMPLE_LIMIT).collect():
        vals = [None if r[c] is None else str(r[c]) for c in cols]
        out.append(vals[0] if len(vals) == 1 else vals)
    return out

# COMMAND ----------

# Read Bronze and curated target through session temp views only
spark.table(f"{bronze_schema}.claims").createOrReplaceTempView("qa_o02_bronze_claims")
spark.table(f"{bronze_schema}.claim_lines").createOrReplaceTempView("qa_o02_bronze_claim_lines")

target_available = True
target_error = ""
try:
    spark.table(f"{curated_schema}.curated_claim_reconciliation").createOrReplaceTempView("qa_o02_target")
except Exception as exc:
    target_available = False
    target_error = type(exc).__name__ + ": " + str(exc)[:300]

claims_b = spark.table("qa_o02_bronze_claims")
lines_b = spark.table("qa_o02_bronze_claim_lines")
tgt = spark.table("qa_o02_target") if target_available else None

record("O02-A00", "Curated target table is readable", "O02-R01", "table readable",
       "readable" if target_available else "not readable: " + target_error,
       "pass" if target_available else "error")

# COMMAND ----------

# Independent expectation built from Bronze per DOMD
# O02-R01: non-void claims, trimmed claim_id / encounter_id; O02-R05: header parse
claims_nv = claims_b.filter(F.col("claim_status") != F.lit("VOID"))
exp_claims = claims_nv.select(
    F.trim(F.col("claim_id")).alias("claim_id"),
    F.trim(F.col("encounter_id")).alias("exp_encounter_id"),
    F.col("payer_code").alias("exp_payer_code"),
    F.col("claim_status").alias("exp_claim_status"),
    F.col("currency_code").alias("exp_currency_code"),
    F.col("billed_total_reported").alias("raw_billed_total_reported"),
    F.expr("try_cast(regexp_replace(trim(billed_total_reported), ',', '') as decimal(12,2))").alias("exp_header_billed_total"),
)
exp_claims.createOrReplaceTempView("qa_o02_exp_claims")

# O02-R02 / O02-R06: non-void lines matched to non-void claims on trimmed claim_id (source grain)
lines_typed = lines_b.select(
    F.trim(F.col("claim_id")).alias("claim_id"),
    F.col("line_number"),
    F.col("is_void"),
    F.col("quantity").alias("raw_quantity"),
    F.col("unit_price").alias("raw_unit_price"),
    F.col("billed_amount").alias("raw_billed_amount"),
    F.col("paid_amount").alias("raw_paid_amount"),
    F.expr("try_cast(trim(quantity) as decimal(18,3))").alias("q"),
    F.expr("try_cast(trim(unit_price) as decimal(18,3))").alias("up"),
    F.expr("try_cast(trim(billed_amount) as decimal(18,2))").alias("ba"),
    F.expr("try_cast(trim(paid_amount) as decimal(18,2))").alias("pa"),
)
claim_keys = exp_claims.select("claim_id").distinct()
lines_elig = (lines_typed
              .filter(F.col("is_void") != F.lit("Y"))
              .join(claim_keys, "claim_id", "left_semi"))
# Line rule O02-R06, quantity x unit_price rounded HALF_UP (Spark round on decimal is half-up)
lines_elig = lines_elig.withColumn("exp_line_value", F.round(F.col("q") * F.col("up"), 2))
lines_elig = lines_elig.withColumn(
    "is_exception",
    F.coalesce((F.col("q") <= F.lit(0)) | (F.col("pa") > F.col("ba")) | (F.col("ba") != F.col("exp_line_value")), F.lit(False)),
)
lines_elig.createOrReplaceTempView("qa_o02_eligible_lines")

line_agg = lines_elig.groupBy("claim_id").agg(
    F.count(F.lit(1)).alias("agg_line_count"),
    F.sum("ba").alias("agg_billed"),
    F.sum("pa").alias("agg_paid"),
    F.sum(F.when(F.col("is_exception"), F.lit(1)).otherwise(F.lit(0))).alias("agg_exc"),
)

zero2 = F.lit(0).cast("decimal(12,2)")
expected = (exp_claims.join(line_agg, "claim_id", "left")
            .withColumn("exp_line_count", F.coalesce(F.col("agg_line_count"), F.lit(0)).cast("int"))
            .withColumn("exp_billed_amount_total", F.coalesce(F.col("agg_billed"), zero2).cast("decimal(12,2)"))
            .withColumn("exp_paid_amount_total", F.coalesce(F.col("agg_paid"), zero2).cast("decimal(12,2)"))
            .withColumn("exp_outstanding_amount", (F.col("exp_billed_amount_total") - F.col("exp_paid_amount_total")).cast("decimal(12,2)"))
            .withColumn("exp_exception_line_count", F.coalesce(F.col("agg_exc"), F.lit(0)).cast("int"))
            .withColumn("exp_has_line_exception", F.when(F.col("exp_exception_line_count") > 0, F.lit("Y")).otherwise(F.lit("N")))
            .withColumn("exp_reconciliation_status",
                        F.when(F.col("exp_header_billed_total") == F.col("exp_billed_amount_total"), F.lit("BALANCED"))
                        .otherwise(F.lit("MISMATCH"))))
expected.createOrReplaceTempView("qa_o02_expected")

# COMMAND ----------

# Source preconditions (source grain) - ambiguous or unparseable inputs are reported as error, not guessed


def chk_null_status():
    bad = claims_b.filter(F.col("claim_status").isNull())
    n = bad.count()
    return (f"{n} claims with null claim_status", "pass" if n == 0 else "error",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-P01", "Bronze claims have a claim_status so the VOID filter is unambiguous", "O02-R01",
          "0 null claim_status", chk_null_status, "source")


def chk_null_isvoid():
    bad = lines_b.filter(F.col("is_void").isNull())
    n = bad.count()
    return (f"{n} lines with null is_void", "pass" if n == 0 else "error",
            keys_of(bad, ["claim_id", "line_number"]), n)


run_check("O02-P02", "Bronze claim_lines have is_void so the void-line filter is unambiguous", "O02-R02",
          "0 null is_void", chk_null_isvoid, "source")


def chk_src_unique():
    bad = exp_claims.groupBy("claim_id").count().filter(F.col("count") > 1)
    n = bad.count()
    return (f"{n} trimmed non-void claim_id values occur more than once", "pass" if n == 0 else "error",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-P03", "Non-void Bronze claims are unique on trimmed claim_id (grain is derivable)", "O02-R01",
          "0 duplicate keys", chk_src_unique, "source")


def chk_header_parse():
    bad = exp_claims.filter(F.col("raw_billed_total_reported").isNotNull() & F.col("exp_header_billed_total").isNull())
    n = bad.count()
    return (f"{n} non-void claims whose billed_total_reported does not parse after removing separators",
            "pass" if n == 0 else "error", keys_of(bad, ["claim_id"]), n)


run_check("O02-P04", "billed_total_reported parses to decimal(12,2) after removing thousands separators", "O02-R05",
          "0 unparseable headers", chk_header_parse, "source")


def chk_line_parse():
    bad = lines_elig.filter(F.col("q").isNull() | F.col("up").isNull() | F.col("ba").isNull() | F.col("pa").isNull())
    n = bad.count()
    return (f"{n} eligible lines with an unparseable quantity/unit_price/billed_amount/paid_amount",
            "pass" if n == 0 else "error", keys_of(bad, ["claim_id", "line_number"]), n)


run_check("O02-P05", "Eligible line numeric fields parse as exact decimals", "O02-R03; O02-R06",
          "0 unparseable lines", chk_line_parse, "source")

# COMMAND ----------

# Target schema: presence, type, required, length (Mappings rows 14-26)
spec = [
    ("claim_id", "string", 12, True, "O02-R01"),
    ("encounter_id", "string", 12, False, "O02-R01"),
    ("payer_code", "string", 6, True, "O02-R01"),
    ("claim_status", "string", 8, True, "O02-R01"),
    ("line_count", "int", None, True, "O02-R02"),
    ("billed_amount_total", "decimal(12,2)", None, True, "O02-R03"),
    ("paid_amount_total", "decimal(12,2)", None, True, "O02-R03"),
    ("outstanding_amount", "decimal(12,2)", None, True, "O02-R04"),
    ("header_billed_total", "decimal(12,2)", None, True, "O02-R05"),
    ("reconciliation_status", "string", 8, True, "O02-R05"),
    ("exception_line_count", "int", None, True, "O02-R06"),
    ("has_line_exception", "string", 1, True, "O02-R06"),
    ("currency_code", "string", 3, True, "O02-R01"),
]

tgt_types = {}
if target_available:
    tgt_types = {f.name: f.dataType.simpleString() for f in tgt.schema.fields}

for (cname, ctype, clen, creq, crule) in spec:
    if not target_available:
        record(f"O02-T-{cname}", f"Column {cname} present with type {ctype}", crule, ctype,
               "target not readable", "error")
        continue
    observed_type = tgt_types.get(cname)
    if observed_type is None:
        record(f"O02-T-{cname}", f"Column {cname} present with type {ctype}", crule, ctype, "column missing", "fail")
        continue
    record(f"O02-T-{cname}", f"Column {cname} present with type {ctype}", crule, ctype, observed_type,
           "pass" if observed_type == ctype else "fail")

    if creq:
        def chk_req(cname=cname):
            bad = tgt.filter(F.col(cname).isNull())
            n = bad.count()
            return (f"{n} null values", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)
        run_check(f"O02-N-{cname}", f"Required column {cname} has no nulls", crule, "0 nulls", chk_req)

    if clen is not None:
        def chk_len(cname=cname, clen=clen):
            bad = tgt.filter(F.length(F.col(cname).cast("string")) > F.lit(clen))
            n = bad.count()
            return (f"{n} values longer than {clen}", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)
        run_check(f"O02-L-{cname}", f"Column {cname} length <= {clen}", crule, f"0 values longer than {clen}", chk_len)

# COMMAND ----------

# O02-R01 / QS-06: grain, key uniqueness, completeness against Bronze


def chk_grain():
    total = tgt.count()
    dup = tgt.groupBy("claim_id").count().filter(F.col("count") > 1)
    n = dup.count()
    return (f"{total} rows, {n} duplicated claim_id values", "pass" if n == 0 else "fail",
            keys_of(dup, ["claim_id"]), n)


run_check("O02-A01", "Target has one row per claim_id (unique business key)", "O02-R01",
          "0 duplicated claim_id", chk_grain)


def chk_missing():
    exp_n = claim_keys.count()
    bad = claim_keys.join(tgt.select("claim_id"), "claim_id", "left_anti")
    n = bad.count()
    return (f"{n} of {exp_n} expected non-void claims missing from target", "pass" if n == 0 else "fail",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-A02", "Every non-void Bronze claim (incl. resubmissions and claims without lines) is in target",
          "O02-R01; QS-06", "0 missing claims", chk_missing)


def chk_extra():
    bad = tgt.select("claim_id").join(claim_keys, "claim_id", "left_anti")
    n = bad.count()
    return (f"{n} target claim_id values not among non-void Bronze claims", "pass" if n == 0 else "fail",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-A03", "Target contains no claims outside the non-void Bronze set (VOID claims excluded)",
          "O02-R01; QS-06", "0 extra claims", chk_extra)


def chk_void_excluded():
    void_keys = claims_b.filter(F.col("claim_status") == F.lit("VOID")).select(F.trim(F.col("claim_id")).alias("claim_id"))
    bad = tgt.select("claim_id", "claim_status").filter(F.col("claim_status") == F.lit("VOID"))
    bad2 = tgt.select("claim_id").join(void_keys.join(claim_keys, "claim_id", "left_anti"), "claim_id", "left_semi")
    n = bad.count() + bad2.count()
    return (f"{n} VOID claims present", "pass" if n == 0 else "fail",
            keys_of(bad, ["claim_id"]) + keys_of(bad2, ["claim_id"]), n)


run_check("O02-A04", "Claims with claim_status = 'VOID' are excluded", "O02-R01", "0 VOID claims", chk_void_excluded)


def chk_trim_keys():
    bad = tgt.filter((F.col("claim_id") != F.trim(F.col("claim_id"))) |
                     (F.col("encounter_id").isNotNull() & (F.col("encounter_id") != F.trim(F.col("encounter_id")))))
    n = bad.count()
    return (f"{n} rows with untrimmed claim_id/encounter_id", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)


run_check("O02-A05", "claim_id and encounter_id carry no surrounding spaces", "O02-R01", "0 untrimmed values", chk_trim_keys)

# COMMAND ----------

# Value comparisons, target vs independently derived expectation, joined on claim_id
joined = tgt.join(expected, "claim_id", "inner") if target_available else None

compare = [
    ("O02-A06", "encounter_id = trim(claims.encounter_id)", "O02-R01", "encounter_id", "exp_encounter_id"),
    ("O02-A07", "payer_code copied unchanged", "O02-R01", "payer_code", "exp_payer_code"),
    ("O02-A08", "claim_status copied unchanged", "O02-R01", "claim_status", "exp_claim_status"),
    ("O02-A09", "currency_code copied unchanged", "O02-R01", "currency_code", "exp_currency_code"),
    ("O02-A10", "line_count = number of non-void lines matched on trimmed claim_id; 0 when none", "O02-R02; QS-07", "line_count", "exp_line_count"),
    ("O02-A11", "billed_amount_total = exact decimal sum of non-void line billed_amount; 0.00 when none", "O02-R03; QS-07", "billed_amount_total", "exp_billed_amount_total"),
    ("O02-A12", "paid_amount_total = exact decimal sum of non-void line paid_amount; 0.00 when none", "O02-R03; QS-07", "paid_amount_total", "exp_paid_amount_total"),
    ("O02-A13", "outstanding_amount = expected billed total - expected paid total", "O02-R04", "outstanding_amount", "exp_outstanding_amount"),
    ("O02-A14", "header_billed_total = billed_total_reported without thousands separators as decimal(12,2)", "O02-R05; QS-08", "header_billed_total", "exp_header_billed_total"),
    ("O02-A15", "reconciliation_status BALANCED iff header equals line billed total, else MISMATCH", "O02-R05; QS-08", "reconciliation_status", "exp_reconciliation_status"),
    ("O02-A16", "exception_line_count = non-void lines breaking the line rule", "O02-R06; QS-09", "exception_line_count", "exp_exception_line_count"),
    ("O02-A17", "has_line_exception Y when exception_line_count > 0 else N (from source lines)", "O02-R06; QS-09", "has_line_exception", "exp_has_line_exception"),
]

for (aid, desc, rule, tcol, ecol) in compare:
    def chk_cmp(tcol=tcol, ecol=ecol):
        total = joined.count()
        bad = joined.filter(~F.col(tcol).eqNullSafe(F.col(ecol)))
        n = bad.count()
        return (f"{n} mismatching rows of {total} compared", "pass" if n == 0 else "fail",
                keys_of(bad, ["claim_id"]), n)
    run_check(aid, desc, rule, "0 mismatching rows", chk_cmp)

# COMMAND ----------

# Target-internal consistency rules


def chk_outstanding_internal():
    bad = tgt.filter(~(F.col("outstanding_amount") == (F.col("billed_amount_total") - F.col("paid_amount_total"))))
    n = bad.count()
    return (f"{n} rows where outstanding != billed - paid", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)


run_check("O02-A18", "outstanding_amount = billed_amount_total - paid_amount_total in target (may be negative)",
          "O02-R04", "0 violating rows", chk_outstanding_internal)


def chk_recon_internal():
    bad = tgt.filter(~F.col("reconciliation_status").isin("BALANCED", "MISMATCH") |
                     ((F.col("header_billed_total") == F.col("billed_amount_total")) & (F.col("reconciliation_status") != F.lit("BALANCED"))) |
                     ((F.col("header_billed_total") != F.col("billed_amount_total")) & (F.col("reconciliation_status") != F.lit("MISMATCH"))))
    n = bad.count()
    return (f"{n} rows with inconsistent reconciliation_status", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)


run_check("O02-A19", "reconciliation_status consistent with target header_billed_total vs billed_amount_total",
          "O02-R05", "0 violating rows", chk_recon_internal)


def chk_flag_internal():
    bad = tgt.filter(~F.col("has_line_exception").isin("Y", "N") |
                     ((F.col("exception_line_count") > 0) & (F.col("has_line_exception") != F.lit("Y"))) |
                     ((F.col("exception_line_count") <= 0) & (F.col("has_line_exception") != F.lit("N"))) |
                     (F.col("exception_line_count") > F.col("line_count")) | (F.col("exception_line_count") < 0))
    n = bad.count()
    return (f"{n} rows with inconsistent exception flag/count", "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)


run_check("O02-A20", "has_line_exception consistent with exception_line_count; 0 <= count <= line_count",
          "O02-R06", "0 violating rows", chk_flag_internal)


def chk_mismatch_not_corrected():
    # QS-08: mismatching headers are flagged, not corrected (header keeps parsed source value)
    mism = expected.filter(F.col("exp_reconciliation_status") == F.lit("MISMATCH")).select("claim_id", "exp_header_billed_total")
    j = mism.join(tgt.select("claim_id", "header_billed_total", "reconciliation_status"), "claim_id", "inner")
    bad = j.filter(~F.col("header_billed_total").eqNullSafe(F.col("exp_header_billed_total")) |
                   (F.col("reconciliation_status") != F.lit("MISMATCH")))
    n = bad.count()
    return (f"{j.count()} mismatching headers checked, {n} corrected or not flagged", "pass" if n == 0 else "fail",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-A21", "Mismatching headers are flagged MISMATCH and keep the reported header value",
          "O02-R05; QS-08", "0 corrected/unflagged mismatches", chk_mismatch_not_corrected)

# COMMAND ----------

# Source-grain checks (O02-R02, O02-R03, O02-R06)


def chk_line_reconcile():
    exp_lines = lines_elig.count()
    exp_billed = lines_elig.agg(F.sum("ba")).collect()[0][0]
    exp_paid = lines_elig.agg(F.sum("pa")).collect()[0][0]
    row = tgt.agg(F.sum("line_count").alias("lc"), F.sum("billed_amount_total").alias("b"),
                  F.sum("paid_amount_total").alias("p")).collect()[0]
    obs_lc = int(row["lc"] or 0)
    eb = exp_billed if exp_billed is not None else 0
    ep = exp_paid if exp_paid is not None else 0
    ob = row["b"] if row["b"] is not None else 0
    op = row["p"] if row["p"] is not None else 0
    ok = (obs_lc == exp_lines) and (ob == eb) and (op == ep)
    return (f"target lines={obs_lc}, billed={ob}, paid={op}; source eligible lines={exp_lines}, billed={eb}, paid={ep}",
            "pass" if ok else "fail", [], 0 if ok else 1)


run_check("O02-A22", "Grand totals reconcile to eligible source lines (void lines, lines of void/absent claims ignored)",
          "O02-R02; O02-R03; QS-07", "target totals equal eligible line totals", chk_line_reconcile, "source")


def chk_exception_lines():
    exc = lines_elig.filter(F.col("is_exception")).select("claim_id", "line_number")
    j = exc.join(tgt.select("claim_id", "has_line_exception"), "claim_id", "left")
    bad = j.filter(F.col("has_line_exception").isNull() | (F.col("has_line_exception") != F.lit("Y")))
    n = bad.count()
    return (f"{exc.count()} exception lines at source grain; {n} not reflected in target",
            "pass" if n == 0 else "fail", keys_of(bad, ["claim_id", "line_number"]), n)


run_check("O02-A23", "Each non-void line breaking the line rule (qty<=0, paid>billed, billed != round_half_up(qty*price,2)) flags its claim",
          "O02-R06; QS-09", "0 unflagged exception lines", chk_exception_lines, "source")


def chk_exception_in_balanced():
    bal_exc = expected.filter((F.col("exp_reconciliation_status") == F.lit("BALANCED")) &
                              (F.col("exp_exception_line_count") > 0)).select("claim_id", "exp_exception_line_count")
    j = bal_exc.join(tgt.select("claim_id", "has_line_exception", "exception_line_count"), "claim_id", "left")
    bad = j.filter(F.col("has_line_exception").isNull() | (F.col("has_line_exception") != F.lit("Y")) |
                   ~F.col("exception_line_count").eqNullSafe(F.col("exp_exception_line_count")))
    n = bad.count()
    return (f"{bal_exc.count()} balanced claims with line exceptions; {n} not flagged correctly",
            "pass" if n == 0 else "fail", keys_of(bad, ["claim_id"]), n)


run_check("O02-A24", "Line exceptions inside claims whose totals balance are still flagged", "O02-R06; QS-09",
          "0 unflagged balanced claims", chk_exception_in_balanced, "source")


def chk_no_line_claims():
    nl = expected.filter(F.col("agg_line_count").isNull()).select("claim_id")
    j = nl.join(tgt, "claim_id", "left")
    bad = j.filter(~F.col("line_count").eqNullSafe(F.lit(0)) |
                   ~F.col("billed_amount_total").eqNullSafe(zero2) |
                   ~F.col("paid_amount_total").eqNullSafe(zero2) |
                   ~F.col("exception_line_count").eqNullSafe(F.lit(0)))
    n = bad.count()
    return (f"{nl.count()} claims without eligible lines; {n} without 0 / 0.00 values", "pass" if n == 0 else "fail",
            keys_of(bad, ["claim_id"]), n)


run_check("O02-A25", "Claims with no eligible lines are present with line_count 0 and totals 0.00",
          "O02-R02; O02-R03; QS-06", "0 violating claims", chk_no_line_claims, "source")

# COMMAND ----------

# Evidence file and exit summary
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

finished_at = datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
evidence = {
    "schema_version": "1.0",
    "run_id": run_id,
    "object_id": object_id,
    "qa_revision_hash": qa_revision_sha,
    "started_at": started_at,
    "finished_at": finished_at,
    "assertions": assertions,
    "summary": {"pass": counts["pass"], "fail": counts["fail"], "error": counts["error"],
                "skipped": counts["skipped"], "verdict": verdict},
}
evidence_text = json.dumps(evidence, sort_keys=True, default=str)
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
dbutils.notebook.exit(json.dumps(summary))
