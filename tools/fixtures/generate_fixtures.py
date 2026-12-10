"""Generate the synthetic, uploadable fixtures in _FIXTURES/.

Everything produced here is fictional. Nothing in _FIXTURES/ states or implies an
expected result: expected outcomes are computed separately under eval/.

Usage:  python tools/fixtures/generate_fixtures.py [repo_root]

The output is deterministic (fixed seeds, fixed workbook timestamps), so running the
script twice produces identical CSVs and workbook content.
"""
from __future__ import annotations

import csv
import datetime as dt
import random
import shutil
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

FIXED_TS = dt.datetime(2026, 12, 1, 9, 0, 0)
TWO = Decimal("0.01")


def money(x: Decimal) -> str:
    return str(x.quantize(TWO, rounding=ROUND_HALF_UP))


# --------------------------------------------------------------------------- CSV helpers
def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    with path.open(newline="", encoding="utf-8") as f:
        r = list(csv.reader(f))
    return r[0], r[1:]


# --------------------------------------------------------------------------- flagship data
FIRST = ["Ari", "Bex", "Cato", "Dara", "Elio", "Fen", "Gia", "Hollis", "Ines", "Jory", "Kael", "Lune"]
LAST = ["Quillon", "Marrowby", "Tenleaf", "Vossler", "Ashgrove", "Penhallow", "Brightwick", "Corranby"]


def flagship_sources(seed: int = 4101) -> dict[str, tuple[list[str], list[list[str]]]]:
    rnd = random.Random(seed)
    # patients
    patients = []
    for i in range(1, 61):
        pid = f"P{i:04d}"
        birth = dt.date(1940, 1, 1) + dt.timedelta(days=rnd.randint(0, 29000))
        postal = f"{rnd.randint(0, 99999):05d}"
        if i % 7 == 0:
            postal = "0" + postal[1:]
        deleted = "Y" if i in (13, 37, 59) else "N"
        patients.append([pid, rnd.choice(FIRST), rnd.choice(LAST), birth.isoformat(),
                         rnd.choice(["F", "M", "U"]), postal, deleted])
    # make one birthday fall exactly on an encounter date boundary later
    patients[4][3] = "1980-03-15"

    providers = [(f"PRV{i:03d}", f"Synthetic Provider {i:03d}") for i in range(1, 13)]
    facilities = [(f"FAC{i:02d}", f"Synthetic Care Center {i:02d}") for i in range(1, 6)]
    encounters = []
    for i in range(1, 201):
        eid = f"E{i:06d}"
        pid = f"P{rnd.randint(1, 60):04d}"
        if i in (41, 142):
            pid = "P0999"  # orphan: no such patient
        if i == 5:
            pid = "P0005"  # birthday boundary case below
        raw_pid = pid
        if i % 12 == 0:
            raw_pid = pid + "  "  # trailing spaces: key must be trimmed before joining
        if i % 31 == 0:
            raw_pid = " " + pid
        etype = rnd.choice(["IP", "OP", "OP", "ER"])
        if i in (77, 160):
            etype = "XX"
        edate = dt.date(2026, 1, 1) + dt.timedelta(days=rnd.randint(0, 180))
        if i == 5:
            edate = dt.date(2026, 3, 15)
        discharge = ""
        if etype == "IP":
            discharge = (edate + dt.timedelta(days=rnd.randint(0, 9))).isoformat()
        prv = rnd.choice(providers)
        fac = rnd.choice(facilities)
        deleted = "Y" if i in (9, 58, 99, 120, 171, 188) else "N"
        encounters.append([eid, raw_pid, edate.isoformat(), etype, discharge, prv[0], prv[1],
                           fac[0], fac[1], deleted])

    claims, lines = [], []
    cnum = 0
    for enc in encounters:
        if enc[-1] == "Y" and rnd.random() < 0.5:
            continue
        if rnd.random() < 0.08:
            continue
        cnum += 1
        cid = f"C{cnum:06d}"
        cdate = (dt.date.fromisoformat(enc[2]) + dt.timedelta(days=rnd.randint(1, 20))).isoformat()
        status = rnd.choice(["PAID", "PAID", "PAID", "DENIED", "SUBMITTED"])
        if cnum % 37 == 0:
            status = "VOID"
        nlines = 0 if cnum in (15, 88, 140) else rnd.randint(1, 5)
        billed_sum = Decimal("0")
        for ln in range(1, nlines + 1):
            qty = rnd.randint(1, 4)
            unit = Decimal(rnd.randint(1500, 45000)) / 100
            if (cnum + ln) % 23 == 0:
                unit = Decimal(rnd.randint(15000, 45000)) / 1000  # three decimals: rounding matters
            billed = (Decimal(qty) * unit).quantize(TWO, rounding=ROUND_HALF_UP)
            if (cnum * 7 + ln) % 61 == 0:
                billed += Decimal("5.00")  # line exception: billed != qty x unit
            ratio = Decimal(rnd.randint(50, 100)) / 100
            paid = (billed * ratio).quantize(TWO, rounding=ROUND_HALF_UP) if status == "PAID" else Decimal("0.00")
            if (cnum * 3 + ln) % 53 == 0 and status == "PAID":
                paid = billed + Decimal("12.50")  # line exception: paid > billed
            void = "Y" if (cnum + ln * 5) % 29 == 0 else "N"
            if void == "N":
                billed_sum += billed
            lines.append([cid, str(ln), f"PX-{rnd.randint(100, 399)}", str(qty), str(unit),
                          money(billed), money(paid), void])
        reported = billed_sum
        if cnum % 19 == 0:
            reported += Decimal("25.00")  # reported header total disagrees with lines
        claims.append([cid, enc[0], cdate, f"PAY{rnd.randint(1, 4):02d}", status, money(reported), "USD"])

    return {
        "patients": (["patient_id", "first_name", "last_name", "birth_date", "sex_code", "postal_code", "is_deleted"], patients),
        "encounters": (["encounter_id", "patient_id", "encounter_date", "encounter_type_code", "discharge_date",
                        "provider_id", "provider_name", "facility_code", "facility_name", "is_deleted"], encounters),
        "claims": (["claim_id", "encounter_id", "claim_date", "payer_code", "claim_status", "billed_total_reported", "currency_code"], claims),
        "claim_lines": (["claim_id", "line_number", "procedure_code", "quantity", "unit_price", "billed_amount", "paid_amount", "is_void"], lines),
    }


# --------------------------------------------------------------------------- flagship DOMD content
SOURCES = [
    # source_id, file_name, bronze_table, description, row_grain, key
    ("S01", "patients.csv", "patients", "Fictional patient register", "one row per patient", "patient_id"),
    ("S02", "encounters.csv", "encounters", "Fictional encounters with provider and facility attributes", "one row per encounter", "encounter_id"),
    ("S03", "claims.csv", "claims", "Fictional claim headers", "one row per claim", "claim_id"),
    ("S04", "claim_lines.csv", "claim_lines", "Fictional claim lines with billed and paid amounts", "one row per claim line", "claim_id + line_number"),
]

OBJECTS = [
    # object_id, name, target_table, grain, business_key, merge_strategy, mapping_sheet, sources
    ("O01", "Curated Encounter", "curated_encounter", "one row per encounter_id", "encounter_id", "merge", "Map_O01", "S01, S02"),
    ("O02", "Curated Claim Reconciliation", "curated_claim_reconciliation", "one row per claim_id", "claim_id", "merge", "Map_O02", "S03, S04"),
]

# object_id, target_field, api_obj, api_field, type, length, req, uniq, bronze_col, bronze_table,
# source_field, label, src_len, src_type, source_table, transformation, join_filter, rule_id
MAP_O01 = [
    ("O01", "encounter_id", "Visit", "visitId", "string", 7, "Y", "Y", "encounter_id", "encounters", "encounter_id", "Encounter ID", 7, "string", "encounters", "Populate as-is", "encounters.is_deleted <> 'Y'", "O01-R01"),
    ("O01", "patient_id", "Visit", "patientRef", "string", 5, "Y", "N", "patient_id", "encounters", "patient_id", "Patient ID", 8, "string", "encounters", "Trim leading and trailing spaces", "", "O01-R02"),
    ("O01", "patient_full_name", "Visit", "patientName", "string", 60, "N", "N", "last_name; first_name", "patients", "last_name; first_name", "Patient name", 30, "string", "patients", "Concatenate last_name, ', ', first_name. Null when no matching patient", "LEFT JOIN patients ON trim(encounters.patient_id) = patients.patient_id AND patients.is_deleted <> 'Y'", "O01-R03"),
    ("O01", "patient_age_at_encounter", "Visit", "ageYears", "int", None, "N", "N", "birth_date", "patients", "birth_date", "Birth date", 10, "date (YYYY-MM-DD)", "patients", "Refer to tab Rules (O01-R04)", "same join as O01-R03", "O01-R04"),
    ("O01", "patient_sex_code", "Visit", "sex", "string", 1, "N", "N", "sex_code", "patients", "sex_code", "Sex code", 1, "string", "patients", "Populate as-is", "same join as O01-R03", "O01-R05"),
    ("O01", "patient_postal_code", "Visit", "postalCode", "string", 5, "N", "N", "postal_code", "patients", "postal_code", "Postal code", 5, "string", "patients", "Populate as-is (keep leading zeros)", "same join as O01-R03", "O01-R06"),
    ("O01", "patient_match_flag", "Visit", "patientMatched", "string", 1, "Y", "N", "N/A", "N/A", "N/A", "N/A", None, "N/A", "N/A", "Refer to tab Rules (O01-R07)", "", "O01-R07"),
    ("O01", "encounter_date", "Visit", "visitDate", "date", None, "Y", "N", "encounter_date", "encounters", "encounter_date", "Encounter date", 10, "date (YYYY-MM-DD)", "encounters", "Convert to date", "", "O01-R08"),
    ("O01", "encounter_type_code", "Visit", "visitType", "string", 2, "Y", "N", "encounter_type_code", "encounters", "encounter_type_code", "Encounter type", 2, "string", "encounters", "Populate as-is", "", "O01-R09"),
    ("O01", "encounter_type_desc", "Visit", "visitTypeName", "string", 20, "Y", "N", "encounter_type_code", "encounters", "encounter_type_code", "Encounter type", 2, "string", "encounters", "Refer to tab Rules (O01-R10)", "", "O01-R10"),
    ("O01", "discharge_date", "Visit", "dischargeDate", "date", None, "N", "N", "discharge_date", "encounters", "discharge_date", "Discharge date", 10, "date (YYYY-MM-DD)", "encounters", "Convert to date; blank becomes null", "", "O01-R11"),
    ("O01", "length_of_stay_days", "Visit", "lengthOfStay", "int", None, "N", "N", "N/A", "N/A", "N/A", "N/A", None, "N/A", "N/A", "Refer to tab Rules (O01-R12)", "", "O01-R12"),
    ("O01", "provider_id", "Visit", "providerId", "string", 6, "Y", "N", "provider_id", "encounters", "provider_id", "Provider ID", 6, "string", "encounters", "Populate as-is", "", "O01-R13"),
    ("O01", "provider_name", "Visit", "providerName", "string", 40, "N", "N", "provider_name", "encounters", "provider_name", "Provider name", 40, "string", "encounters", "Populate as-is", "", "O01-R13"),
    ("O01", "facility_code", "Visit", "facilityCode", "string", 5, "Y", "N", "facility_code", "encounters", "facility_code", "Facility code", 5, "string", "encounters", "Populate as-is", "", "O01-R13"),
    ("O01", "facility_name", "Visit", "facilityName", "string", 40, "N", "N", "facility_name", "encounters", "facility_name", "Facility name", 40, "string", "encounters", "Populate as-is", "", "O01-R13"),
]
MAP_O02 = [
    ("O02", "claim_id", "Claim", "claimId", "string", 7, "Y", "Y", "claim_id", "claims", "claim_id", "Claim ID", 7, "string", "claims", "Populate as-is", "claims.claim_status <> 'VOID'", "O02-R01"),
    ("O02", "encounter_id", "Claim", "visitRef", "string", 7, "Y", "N", "encounter_id", "claims", "encounter_id", "Encounter ID", 7, "string", "claims", "Populate as-is", "", "O02-R02"),
    ("O02", "claim_date", "Claim", "claimDate", "date", None, "Y", "N", "claim_date", "claims", "claim_date", "Claim date", 10, "date (YYYY-MM-DD)", "claims", "Convert to date", "", "O02-R03"),
    ("O02", "payer_code", "Claim", "payer", "string", 5, "Y", "N", "payer_code", "claims", "payer_code", "Payer", 5, "string", "claims", "Populate as-is", "", "O02-R03"),
    ("O02", "claim_status", "Claim", "status", "string", 10, "Y", "N", "claim_status", "claims", "claim_status", "Claim status", 10, "string", "claims", "Populate as-is", "", "O02-R03"),
    ("O02", "line_count", "Claim", "lineCount", "int", None, "Y", "N", "claim_id", "claim_lines", "claim_id", "Claim ID", 7, "string", "claim_lines", "Refer to tab Rules (O02-R04)", "claim_lines.is_void <> 'Y'", "O02-R04"),
    ("O02", "billed_amount_total", "Claim", "billedTotal", "decimal(14,2)", None, "Y", "N", "billed_amount", "claim_lines", "billed_amount", "Billed amount", 12, "decimal text", "claim_lines", "Refer to tab Rules (O02-R05)", "claim_lines.is_void <> 'Y'", "O02-R05"),
    ("O02", "paid_amount_total", "Claim", "paidTotal", "decimal(14,2)", None, "Y", "N", "paid_amount", "claim_lines", "paid_amount", "Paid amount", 12, "decimal text", "claim_lines", "Refer to tab Rules (O02-R05)", "claim_lines.is_void <> 'Y'", "O02-R05"),
    ("O02", "billed_total_reported", "Claim", "billedTotalReported", "decimal(14,2)", None, "Y", "N", "billed_total_reported", "claims", "billed_total_reported", "Reported billed total", 12, "decimal text", "claims", "Convert to decimal(14,2)", "", "O02-R06"),
    ("O02", "billed_variance", "Claim", "billedVariance", "decimal(14,2)", None, "Y", "N", "N/A", "N/A", "N/A", "N/A", None, "N/A", "N/A", "Refer to tab Rules (O02-R07)", "", "O02-R07"),
    ("O02", "reconciliation_status", "Claim", "reconciliation", "string", 10, "Y", "N", "N/A", "N/A", "N/A", "N/A", None, "N/A", "N/A", "Refer to tab Rules (O02-R08)", "", "O02-R08"),
    ("O02", "line_exception_count", "Claim", "lineExceptions", "int", None, "Y", "N", "N/A", "claim_lines", "N/A", "N/A", None, "N/A", "claim_lines", "Refer to tab Rules (O02-R09)", "claim_lines.is_void <> 'Y'", "O02-R09"),
    ("O02", "has_line_exception", "Claim", "hasLineException", "string", 1, "Y", "N", "N/A", "N/A", "N/A", "N/A", None, "N/A", "N/A", "Set to 'Y' when line_exception_count > 0, otherwise 'N'", "", "O02-R10"),
]

RULES = [
    # rule_id, object_id, grain, rule_text
    ("O01-R01", "O01", "target", "One row per encounter_id. Exclude encounters where is_deleted = 'Y'. encounter_id must be unique and non-null."),
    ("O01-R02", "O01", "target", "patient_id is the encounters.patient_id value with leading and trailing spaces removed."),
    ("O01-R03", "O01", "target", "Join patients on trimmed patient_id, only to patients with is_deleted <> 'Y'. Keep every encounter (left join). Name format: last_name + ', ' + first_name."),
    ("O01-R04", "O01", "target", "Age in whole years at encounter_date: years between birth_date and encounter_date, minus 1 if the birthday has not yet occurred in that year. A birthday on the encounter date counts as reached. Null when no matching patient."),
    ("O01-R05", "O01", "target", "Patient attributes are null when no matching patient."),
    ("O01-R06", "O01", "target", "postal_code is text; leading zeros must be preserved."),
    ("O01-R07", "O01", "target", "patient_match_flag = 'Y' when a non-deleted patient matched, otherwise 'N'."),
    ("O01-R08", "O01", "target", "Dates are supplied as YYYY-MM-DD."),
    ("O01-R09", "O01", "target", "encounter_type_code is copied without change, including unrecognized codes."),
    ("O01-R10", "O01", "target", "encounter_type_desc: IP -> 'Inpatient'; OP -> 'Outpatient'; ER -> 'Emergency'; any other code -> 'Unknown'."),
    ("O01-R11", "O01", "target", "discharge_date blank in source becomes null."),
    ("O01-R12", "O01", "target", "length_of_stay_days = discharge_date - encounter_date in days when discharge_date is present; null otherwise. Must not be negative."),
    ("O01-R13", "O01", "target", "Provider and facility attributes are taken from the encounter row."),
    ("O02-R01", "O02", "target", "One row per claim_id. Exclude claims where claim_status = 'VOID'. claim_id must be unique and non-null."),
    ("O02-R02", "O02", "target", "encounter_id is copied from the claim. It is not validated against encounters in this object."),
    ("O02-R03", "O02", "target", "Claim header attributes are copied from the claim row; claim_date converted to date."),
    ("O02-R04", "O02", "target", "line_count = number of claim_lines for the claim with is_void <> 'Y'. Claims with no such lines have line_count = 0."),
    ("O02-R05", "O02", "target", "billed_amount_total and paid_amount_total = sum of billed_amount / paid_amount over lines with is_void <> 'Y', exact decimal arithmetic, scale 2. Claims with no such lines have totals 0.00."),
    ("O02-R06", "O02", "target", "billed_total_reported is the header value converted to decimal(14,2)."),
    ("O02-R07", "O02", "target", "billed_variance = billed_total_reported - billed_amount_total."),
    ("O02-R08", "O02", "target", "reconciliation_status = 'BALANCED' when billed_variance = 0.00, otherwise 'VARIANCE'."),
    ("O02-R09", "O02", "source", "Line exception (evaluate on each non-void line before aggregation): paid_amount > billed_amount, OR billed_amount <> round_half_up(quantity x unit_price, 2), OR quantity <= 0. line_exception_count = number of non-void lines that meet any condition."),
    ("O02-R10", "O02", "target", "has_line_exception = 'Y' when line_exception_count > 0, otherwise 'N'."),
]

JOINS = [
    # object_id, left_table, right_table, join_type, condition, expected_cardinality, filters
    ("O01", "encounters", "patients", "left", "trim(encounters.patient_id) = patients.patient_id", "many-to-one", "encounters.is_deleted <> 'Y'; patients.is_deleted <> 'Y'"),
    ("O02", "claims", "claim_lines", "left (aggregate lines to claim first)", "claims.claim_id = claim_lines.claim_id", "one-to-many", "claims.claim_status <> 'VOID'; claim_lines.is_void <> 'Y'"),
]

QA_SCENARIOS = [
    # scenario_id, object_id, rule_ids, what to check (phrased as a rule, never an outcome)
    ("QS-01", "O01", "O01-R01", "Curated row count equals the number of distinct non-deleted encounter_id values; no duplicate or null keys."),
    ("QS-02", "O01", "O01-R02, O01-R03", "Encounters whose patient_id has surrounding spaces still match their patient."),
    ("QS-03", "O01", "O01-R03, O01-R07", "Encounters with no matching non-deleted patient are kept with null patient attributes and flag 'N'."),
    ("QS-04", "O01", "O01-R04", "Age is correct for encounters on or just before a patient's birthday."),
    ("QS-05", "O01", "O01-R10", "Unrecognized encounter type codes map to 'Unknown'."),
    ("QS-06", "O01", "O01-R06", "Postal codes keep leading zeros."),
    ("QS-07", "O02", "O02-R01", "Curated row count equals the number of distinct non-void claims; no duplicate or null keys."),
    ("QS-08", "O02", "O02-R04, O02-R05", "Claims with no non-void lines are present with line_count 0 and zero totals."),
    ("QS-09", "O02", "O02-R09", "Line exceptions are evaluated per line before aggregation, including lines whose claim totals look correct."),
    ("QS-10", "O02", "O02-R05, O02-R07, O02-R08", "Totals use exact decimals; variance and reconciliation status follow from them."),
]


def dictionary_rows(sources: dict) -> list[tuple]:
    desc = {
        "patient_id": "Fictional patient identifier", "first_name": "Fictional given name", "last_name": "Fictional family name",
        "birth_date": "Birth date, YYYY-MM-DD", "sex_code": "F, M or U", "postal_code": "Five-character postal code (text)",
        "is_deleted": "Soft-delete flag, Y or N", "encounter_id": "Fictional encounter identifier",
        "encounter_date": "Encounter date, YYYY-MM-DD", "encounter_type_code": "IP, OP, ER (other values may occur)",
        "discharge_date": "Discharge date for inpatient stays, YYYY-MM-DD; blank otherwise", "provider_id": "Fictional provider identifier",
        "provider_name": "Fictional provider name", "facility_code": "Fictional facility code", "facility_name": "Fictional facility name",
        "claim_id": "Fictional claim identifier", "claim_date": "Claim date, YYYY-MM-DD", "payer_code": "Fictional payer code",
        "claim_status": "SUBMITTED, PAID, DENIED or VOID", "billed_total_reported": "Billed total as reported on the claim header",
        "currency_code": "Always USD in this fixture", "line_number": "Line number within the claim", "procedure_code": "Fictional procedure code",
        "quantity": "Units billed (integer text)", "unit_price": "Price per unit (decimal text, up to 3 decimals)",
        "billed_amount": "Billed amount for the line (decimal text)", "paid_amount": "Paid amount for the line (decimal text)",
        "is_void": "Voided line flag, Y or N",
    }
    out = []
    for table, (header, _) in sources.items():
        for col in header:
            out.append((table, col, "string", desc.get(col, "")))
    return out


# --------------------------------------------------------------------------- workbook writers
HEAD_FILL = PatternFill("solid", fgColor="DDE7F0")
BAND_FILL = PatternFill("solid", fgColor="B7CCE2")
BOLD = Font(bold=True)


def _fix_props(wb: Workbook) -> None:
    wb.properties.created = FIXED_TS
    wb.properties.modified = FIXED_TS
    wb.properties.creator = "Databricks Automation fixture generator"
    wb.properties.lastModifiedBy = "Databricks Automation fixture generator"


def _table_sheet(wb: Workbook, title: str, header: list[str], rows: list, banner: str | None = None) -> None:
    ws = wb.create_sheet(title)
    start = 1
    if banner:
        ws.cell(1, 1, banner).font = Font(bold=True, size=12)
        start = 3
    for c, h in enumerate(header, 1):
        cell = ws.cell(start, c, h)
        cell.font = BOLD
        cell.fill = HEAD_FILL
    for r, row in enumerate(rows, start + 1):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)
    for c in range(1, len(header) + 1):
        ws.column_dimensions[ws.cell(start, c).column_letter].width = 22


MAP_BANDS = [("TARGET / CONSUMER", 8), ("BRONZE LANDING", 2), ("SOURCE SYSTEM", 7), ("TRACE", 1)]
MAP_COLS = ["Object ID", "Target Field", "Consumer API Object", "Consumer API Field", "Data Type", "Length", "Required (Y/N)", "Unique (Y/N)",
            "Bronze Column", "Bronze Table",
            "Source Field", "Field Label", "Source Length", "Source Data Type", "Source Table", "Transformation", "Join / Filter Condition",
            "Rule ID"]


def _mapping_sheet_grouped(wb: Workbook, title: str, rows: list[tuple]) -> None:
    ws = wb.create_sheet(title)
    col = 1
    for band, width in MAP_BANDS:
        ws.cell(1, col, band).font = BOLD
        ws.cell(1, col).fill = BAND_FILL
        ws.cell(1, col).alignment = Alignment(horizontal="center")
        if width > 1:
            ws.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + width - 1)
        col += width
    for c, h in enumerate(MAP_COLS, 1):
        cell = ws.cell(2, c, h)
        cell.font = BOLD
        cell.fill = HEAD_FILL
        ws.column_dimensions[cell.column_letter].width = 20
    for r, row in enumerate(rows, 3):
        for c, v in enumerate(row, 1):
            ws.cell(r, c, v)


def write_flagship_domd(path: Path, sources: dict, *, include_objects: bool = True, objects=None,
                        map_o01=None, map_o02=None, joins=None, extra_sheets: dict | None = None) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    _fix_props(wb)
    readme = wb.create_sheet("Read_Me")
    lines = [
        "Data Object Mapping Document - fictional clinic encounters and claims",
        "All people, providers, facilities, payers, codes and values are fictional.",
        "Sheets: Objects (object inventory), Sources (source inventory), Map_O01 and Map_O02 (field mappings),",
        "Rules, Joins, Data_Dictionary, Relationships, QA_Scenarios, Sample_Mapping.",
    ]
    for i, t in enumerate(lines, 1):
        readme.cell(i, 1, t)
    if include_objects:
        _table_sheet(wb, "Objects", ["Object ID", "Object Name", "Target Table", "Grain", "Business Key", "Merge Strategy", "Mapping Sheet", "Source IDs"],
                     objects or OBJECTS, banner="Object inventory")
    _table_sheet(wb, "Sources", ["Source ID", "File Name", "Bronze Table", "Description", "Row Grain", "Source Key"], SOURCES, banner="Source inventory")
    _mapping_sheet_grouped(wb, "Map_O01", map_o01 or MAP_O01)
    _mapping_sheet_grouped(wb, "Map_O02", map_o02 or MAP_O02)
    _table_sheet(wb, "Rules", ["Rule ID", "Object ID", "Grain (source/target)", "Rule"], RULES)
    _table_sheet(wb, "Joins", ["Object ID", "Left Table", "Right Table", "Join Type", "Condition", "Expected Cardinality", "Filters"], joins or JOINS)
    _table_sheet(wb, "Data_Dictionary", ["Table", "Column", "Bronze Type", "Description"], dictionary_rows(sources))
    _table_sheet(wb, "Relationships", ["Child Table", "Child Column", "Parent Table", "Parent Column", "Notes"], [
        ("encounters", "patient_id", "patients", "patient_id", "Child values may carry surrounding spaces; trim before matching"),
        ("claims", "encounter_id", "encounters", "encounter_id", "Not every encounter has a claim"),
        ("claim_lines", "claim_id", "claims", "claim_id", "One claim has zero or more lines"),
    ])
    _table_sheet(wb, "QA_Scenarios", ["Scenario ID", "Object ID", "Rule IDs", "What to check"], QA_SCENARIOS)
    _table_sheet(wb, "Sample_Mapping", ["Target Field", "Source Value(s)", "Illustrated Result"], [
        ("patient_full_name", "first_name = 'Ari'; last_name = 'Quillon'", "Quillon, Ari"),
        ("encounter_type_desc", "encounter_type_code = 'ER'", "Emergency"),
        ("reconciliation_status", "billed_variance = 0.00", "BALANCED"),
    ])
    for name, (header, rows) in (extra_sheets or {}).items():
        _table_sheet(wb, name, header, rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# --------------------------------------------------------------------------- alternate fixture (library loans)
def alternate_sources(seed: int = 4102) -> dict:
    rnd = random.Random(seed)
    members = []
    for i in range(1, 41):
        members.append([f"M{i:03d}", f"{rnd.choice(FIRST)} {rnd.choice(LAST)}",
                        (dt.date(2024, 1, 1) + dt.timedelta(days=rnd.randint(0, 700))).isoformat(), rnd.choice(["BASIC", "PLUS"])])
    items = []
    for i in range(1, 51):
        items.append([f"IT{i:04d}", f"Fictional Title {i:03d}", rnd.choice(["BOOK", "BOOK", "DISC"]), money(Decimal(rnd.randint(800, 6000)) / 100)])
    loans = []
    for i in range(1, 151):
        ld = dt.date(2026, 3, 1) + dt.timedelta(days=rnd.randint(0, 100))
        due = ld + dt.timedelta(days=21)
        ret = ""
        if rnd.random() < 0.8:
            ret = (ld + dt.timedelta(days=rnd.randint(1, 45))).isoformat()
        loans.append([f"L{i:05d}", f"M{rnd.randint(1, 40):03d}", f"IT{rnd.randint(1, 50):04d}", ld.isoformat(), due.isoformat(), ret])
    return {
        "members": (["member_id", "member_name", "join_date", "tier_code"], members),
        "items": (["item_id", "title", "item_type", "replacement_cost"], items),
        "loans": (["loan_id", "member_id", "item_id", "loan_date", "due_date", "return_date"], loans),
    }


def write_alternate_domd(path: Path) -> None:
    """Single-header layout, one combined mapping sheet, different sheet names."""
    wb = Workbook()
    wb.remove(wb.active)
    _fix_props(wb)
    _table_sheet(wb, "Object List", ["obj_id", "name", "target table", "grain", "key", "write mode"], [
        ("O01", "Loan Detail", "loan_detail", "one row per loan_id", "loan_id", "merge"),
        ("O02", "Member Activity", "member_activity", "one row per member_id", "member_id", "merge"),
    ])
    _table_sheet(wb, "Source List", ["source", "file", "bronze table", "notes"], [
        ("S01", "members.csv", "members", "Fictional library members"),
        ("S02", "items.csv", "items", "Fictional catalogue items"),
        ("S03", "loans.csv", "loans", "Fictional loans; return_date blank while on loan"),
    ])
    _table_sheet(wb, "Mappings", ["obj_id", "target field", "type", "required", "unique", "source table", "source field", "transformation", "rule"], [
        ("O01", "loan_id", "string", "Y", "Y", "loans", "loan_id", "Populate as-is", "A1-R01"),
        ("O01", "member_id", "string", "Y", "N", "loans", "member_id", "Populate as-is", "A1-R01"),
        ("O01", "member_name", "string", "N", "N", "members", "member_name", "Left join members on member_id", "A1-R02"),
        ("O01", "item_title", "string", "N", "N", "items", "title", "Left join items on item_id", "A1-R02"),
        ("O01", "item_type", "string", "N", "N", "items", "item_type", "Left join items on item_id", "A1-R02"),
        ("O01", "loan_date", "date", "Y", "N", "loans", "loan_date", "Convert to date", "A1-R01"),
        ("O01", "due_date", "date", "Y", "N", "loans", "due_date", "Convert to date", "A1-R01"),
        ("O01", "return_date", "date", "N", "N", "loans", "return_date", "Convert to date; blank becomes null", "A1-R01"),
        ("O01", "days_overdue", "int", "Y", "N", "N/A", "N/A", "See rule A1-R03", "A1-R03"),
        ("O01", "late_fee", "decimal(10,2)", "Y", "N", "N/A", "N/A", "See rule A1-R04", "A1-R04"),
        ("O02", "member_id", "string", "Y", "Y", "members", "member_id", "Populate as-is", "A2-R01"),
        ("O02", "member_name", "string", "N", "N", "members", "member_name", "Populate as-is", "A2-R01"),
        ("O02", "tier_code", "string", "Y", "N", "members", "tier_code", "Populate as-is", "A2-R01"),
        ("O02", "loan_count", "int", "Y", "N", "loans", "loan_id", "See rule A2-R02", "A2-R02"),
        ("O02", "open_loan_count", "int", "Y", "N", "loans", "return_date", "See rule A2-R02", "A2-R02"),
        ("O02", "total_late_fees", "decimal(12,2)", "Y", "N", "N/A", "N/A", "See rule A2-R03", "A2-R03"),
    ])
    _table_sheet(wb, "Business Rules", ["rule", "obj_id", "grain", "text"], [
        ("A1-R01", "O01", "target", "One row per loan_id, all loans included."),
        ("A1-R02", "O01", "target", "Member and item attributes from left joins on member_id and item_id; null when not found."),
        ("A1-R03", "O01", "target", "days_overdue = (return_date, or 2026-07-01 when not returned) - due_date in days; 0 when negative."),
        ("A1-R04", "O01", "target", "late_fee = days_overdue x 0.25, capped at the item's replacement_cost; 0.00 when the item is not found. Scale 2."),
        ("A2-R01", "O02", "target", "One row per member_id for every member, including members with no loans."),
        ("A2-R02", "O02", "target", "loan_count = loans for the member; open_loan_count = loans with blank return_date."),
        ("A2-R03", "O02", "source", "total_late_fees = sum of the per-loan late_fee (rule A1-R04) computed on each loan before aggregation."),
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# --------------------------------------------------------------------------- variants
def build_variants(base_dir: Path, out_root: Path, sources: dict) -> None:
    def clone(name: str) -> Path:
        d = out_root / name
        if d.exists():
            shutil.rmtree(d)
        shutil.copytree(base_dir, d)
        return d

    def mutate_csv(d: Path, table: str, fn) -> None:
        header, rows = read_csv(d / f"{table}.csv")
        header, rows = fn(header, rows)
        write_csv(d / f"{table}.csv", header, rows)

    # v01: a declared source column is missing from the CSV
    d = clone("v01_missing_column")
    mutate_csv(d, "claim_lines", lambda h, r: ([c for c in h if c != "paid_amount"], [[v for c, v in zip(h, row) if c != "paid_amount"] for row in r]))

    # v02: the DOMD join names a key column that does not exist
    d = clone("v02_wrong_join_key")
    joins = [list(j) for j in JOINS]
    joins[0][4] = "trim(encounters.patient_ref) = patients.patient_id"
    m1 = [list(m) for m in MAP_O01]
    m1[2][16] = "LEFT JOIN patients ON trim(encounters.patient_ref) = patients.patient_id AND patients.is_deleted <> 'Y'"
    write_flagship_domd(d / "domd.xlsx", sources, joins=[tuple(j) for j in joins], map_o01=[tuple(m) for m in m1])

    # v03: duplicate business keys without a winner rule
    d = clone("v03_duplicate_keys")
    def dup(h, r):
        extra = [list(r[10]), list(r[20])]
        extra[0][2] = "2026-02-02"
        extra[1][3] = "ER"
        return h, r + extra
    mutate_csv(d, "encounters", dup)

    # v04: null keys and blank required values
    d = clone("v04_null_keys")
    def blank(h, r):
        r[3][0] = ""
        r[7][1] = ""
        return h, r
    mutate_csv(d, "claims", blank)

    # v05: header totals balance but individual lines break the line rules
    d = clone("v05_source_grain_trap")
    def comp(h, r):
        idx = {c: i for i, c in enumerate(h)}
        seen = set()
        for row in r:
            if row[idx["is_void"]] == "Y" or row[idx["claim_id"]] in seen:
                continue
            seen.add(row[idx["claim_id"]])
            if len(seen) > 6:
                break
            if len(seen) % 2:
                row[idx["paid_amount"]] = money(Decimal(row[idx["billed_amount"]]) + Decimal("40.00"))
        return h, r
    mutate_csv(d, "claim_lines", comp)

    # v06: schema mismatch - renamed header and a different date format
    d = clone("v06_schema_mismatch")
    def schema(h, r):
        h = ["claim_ref" if c == "claim_id" else c for c in h]
        idx = h.index("claim_date")
        for row in r:
            y, m, dd = row[idx].split("-")
            row[idx] = f"{dd}/{m}/{y}"
        return h, r
    mutate_csv(d, "claims", schema)

    # v07: boundary values
    d = clone("v07_boundary_values")
    def bounds(h, r):
        idx = {c: i for i, c in enumerate(h)}
        r[0][idx["quantity"]] = "0"
        r[1][idx["unit_price"]] = "0.005"
        r[1][idx["quantity"]] = "1"
        r[1][idx["billed_amount"]] = "0.01"
        r[2][idx["paid_amount"]] = r[2][idx["billed_amount"]]
        return h, r
    mutate_csv(d, "claim_lines", bounds)
    def los(h, r):
        idx = {c: i for i, c in enumerate(h)}
        for row in r:
            if row[idx["encounter_type_code"]] == "IP":
                row[idx["discharge_date"]] = row[idx["encounter_date"]]
                break
        return h, r
    mutate_csv(d, "encounters", los)

    # v08: no object inventory - N must be reported unresolved
    d = clone("v08_no_object_inventory")
    write_flagship_domd(d / "domd.xlsx", sources, include_objects=False)

    # v09: three objects declared - outside the two-object scope
    d = clone("v09_three_objects")
    objs = list(OBJECTS) + [("O03", "Curated Patient", "curated_patient", "one row per patient_id", "patient_id", "merge", "Map_O03", "S01")]
    write_flagship_domd(d / "domd.xlsx", sources, objects=objs, extra_sheets={
        "Map_O03": (MAP_COLS, [("O03", "patient_id", "Person", "personId", "string", 5, "Y", "Y", "patient_id", "patients", "patient_id",
                                "Patient ID", 5, "string", "patients", "Populate as-is", "patients.is_deleted <> 'Y'", "O03-R01")]),
    })


# --------------------------------------------------------------------------- main
def main(repo_root: Path) -> None:
    fx = repo_root / "_FIXTURES"
    flagship = fx / "flagship"
    if flagship.exists():
        shutil.rmtree(flagship)
    sources = flagship_sources()
    for table, (header, rows) in sources.items():
        write_csv(flagship / f"{table}.csv", header, rows)
    write_flagship_domd(flagship / "domd.xlsx", sources)

    variants = fx / "variants"
    variants.mkdir(parents=True, exist_ok=True)
    build_variants(flagship, variants, sources)

    alt = fx / "alternate"
    if alt.exists():
        shutil.rmtree(alt)
    for table, (header, rows) in alternate_sources().items():
        write_csv(alt / f"{table}.csv", header, rows)
    write_alternate_domd(alt / "domd.xlsx")
    print("fixtures written to", fx)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2])
