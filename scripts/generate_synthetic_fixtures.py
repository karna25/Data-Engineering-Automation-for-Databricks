"""Generate every synthetic fixture: the flagship and alternate datasets, negative cases and scope cases.

All people, organizations, codes and values are invented. Rows are written out by hand below so each one
has a known purpose; there is no randomness, and the script takes a seed only so that any future filler
data stays reproducible. Rerunning produces byte-identical CSVs and cell-identical workbooks (.xlsx files
embed a timestamp, so compare cell contents, not bytes).

Usage: python scripts/generate_synthetic_fixtures.py [output_root]   (default: the repository root)
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import random
import sys
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

SEED = 4102
ROOT = Path(__file__).resolve().parents[1]
HEAD = Font(bold=True)
BAND = PatternFill("solid", fgColor="DDE7F0")

# =============================================================================== flagship sources
# Clinic encounters and claims. Every row's purpose is listed in eval/row_purposes.json, outside this folder.

PATIENTS = [
    ["patient_id", "first_name", "last_name", "birth_date", "sex_code", "postal_code", "is_deleted"],
    ["P0001", "Ari", "Quillon", "1980-03-14", "F", "00501", "N"],
    ["P0002", "Bex", "Marrow", "1975-11-02", "M", "10234", "N"],
    ["P0003", "Cato", "Vellum", "2010-06-30", "X", "02110", "N"],
    ["P0004", "Dara", "O'Fenwick", "1990-01-01", "F", "30301", "N"],
    ["P0005", 'Eli "Bear"', "Strand", "1968-07-22", "M", "60601", "N"],
    ["P0006", "Fen", "Ashgrove", "1955-12-31", "F", "94105", "Y"],
    ["P0007", "Gil", "Tamsin", "2000-02-29", "M", "73301", "N"],
    ["P0008", "Hale", "Corvin, Jr.", "1985-05-05", "M", "08540", "N"],
    ["P0009", "Isa", "Wren", "1999-09-09", "F", "98101", "N"],
    ["P0010", "Juno", "Pike", "1972-04-18", "F", "02134", "N"],
    ["P0011", "Kit", "Larch", "1988-08-08", "M", "55401", "N"],
    ["P0012", "Lux", "Morrow", "1960-10-10", "F", "19103", "N"],
]

ENCOUNTERS = [
    ["encounter_id", "patient_id", "facility_code", "encounter_date", "discharge_date", "encounter_type_code", "chief_complaint", "is_deleted"],
    ["ENC-0001", "P0001", "FAC01", "2026-03-02", "2026-03-05", "IP", "Chest pain, mild", "N"],
    ["ENC-0002", "P0002", "FAC02", "2026-03-03", "", "OP", "Follow-up visit", "N"],
    ["ENC-0003", " P0002", "FAC01", "2026-03-04", "", "ER", "Laceration 2 cm, left hand", "N"],
    ["ENC-0004", "P0011 ", "FAC03", "2026-03-05", "2026-03-05", "IP", "Observation, same-day discharge", "N"],
    ["ENC-0005", "P0003", "FAC02", "2026-06-29", "", "OP", 'Fever 38.5 °C, "chills"', "N"],
    ["ENC-0006", "P0003", "FAC02", "2026-06-30", "", "OP", "Recheck", "N"],
    ["ENC-0007", "P0006", "FAC01", "2026-03-08", "", "ER", "Dizziness", "N"],
    ["ENC-0008", "P0099", "FAC03", "2026-03-09", "", "OP", "Annual check", "N"],
    ["ENC-0009", "P0004", "FAC01", "2026-03-10", "2026-03-14", "IP", "Pneumonia, 5-day course", "N"],
    ["ENC-0010-B", "P0005", "FAC02", "2026-03-11", "", "ER", "Sprain; ice 20 min", "N"],
    ["ENC-0011", "P0007", "FAC01", "2026-02-28", "", "OP", "Leap-year birthday check", "N"],
    ["ENC-0012", "P0008", "FAC03", "2026-03-12", "", "op", "Lowercase type code", "N"],
    ["ENC-0013", "P0010", "FAC02", "2026-03-13", "", "XX", "Visit type not recorded", "N"],
    ["ENC-0014", "P0001", "FAC01", "2026-03-14", "", "OP", "Second visit, same patient", "N"],
    ["ENC-0015", "P0012", "FAC03", "2026-03-15", "2026-03-18", "IP", "Admission, chart closed", "Y"],
    ["ENC-0016", "P0002", "FAC01", "2026-03-16", "", "ER", "Entered in error", "Y"],
    ["ENC-0017", "P0011", "FAC02", "2026-03-17", "", "IP", "Admitted, still in house", "N"],
    ["ENC-0018", "", "FAC01", "2026-03-18", "", "ER", "Walk-in, not registered", "N"],
    ["ENC-0019", "P0005", "FAC03", "2026-03-19", "2026-03-21", "IP", "Wt 82.5 kg; BP 120/80", "N"],
    ["ENC-0020", "P0010", "FAC01", "2026-03-20", "", "OP", "Routine review", "N"],
]

CLAIMS = [
    ["claim_id", "encounter_id", "payer_code", "claim_date", "claim_status", "billed_total_reported", "currency_code"],
    ["CLM-00001", "ENC-0001", "PAY-A", "2026-03-06", "PAID", "1200.00", "USD"],
    ["CLM-00002", "ENC-0002", "PAY-B", "2026-03-04", "PAID", "150.00", "USD"],
    ["CLM-00003", "ENC-0003", "PAY-A", "2026-03-05", "DENIED", "310.50", "USD"],
    ["CLM-00004", "ENC-0004", "PAY-C", "2026-03-06", "PARTIAL", "845.25", "USD"],
    ["CLM-00005", "ENC-0005", "PAY-B", "2026-06-30", "VOID", "99.00", "USD"],
    ["CLM-00006", "ENC-0007", "PAY-A", "2026-03-09", "PENDING", "0.00", "USD"],
    ["CLM-00007 ", "ENC-0009", "PAY-C", "2026-03-15", "PAID", "2400.00", "USD"],
    ["CLM-00008", "ENC-0009", "PAY-C", "2026-03-16", "PAID", "60.00", "USD"],
    ["CLM-00009", "ENC-0010-B", "PAY-B", "2026-03-12", "PAID", "75.30", "USD"],
    ["CLM-00010", "ENC-0012", "PAY-A", "2026-03-13", "PAID", "37.50", "USD"],
    ["CLM-00011", "ENC-0013", "PAY-B", "2026-03-14", "PAID", "0.00", "USD"],
    ["CLM-00012", "ENC-0014", "PAY-A", "2026-03-15", "PAID", "500.00", "USD"],
    ["CLM-00012-A", "ENC-0014", "PAY-A", "2026-03-20", "PAID", "25.00", "USD"],
    ["CLM-00014", "ENC-0019", "PAY-C", "2026-03-22", "PAID", "1,000.00", "USD"],
    ["CLM-00015", "ENC-0099", "PAY-B", "2026-03-23", "PAID", "88.00", "USD"],
]

CLAIM_LINES = [
    ["claim_id", "line_number", "procedure_code", "quantity", "unit_price", "billed_amount", "paid_amount", "is_void", "line_note"],
    ["CLM-00001", "1", "PX-100", "1", "800.00", "800.00", "640.00", "N", "Room and board"],
    ["CLM-00001", "2", "PX-210", "2", "150.00", "300.00", "240.00", "N", "Imaging, 2 views"],
    ["CLM-00001", "3", "PX-330", "4", "25.00", "100.00", "80.00", "N", 'Dose 5 mg, "PRN"'],
    ["CLM-00002", "1", "PX-120", "1", "150.00", "150.00", "150.00", "N", ""],
    ["CLM-00003", "1", "PX-400", "1", "300.00", "300.00", "0.00", "N", "Denied: no auth"],
    ["CLM-00003", "2", "PX-401", "3", "3.50", "10.50", "0.00", "N", ""],
    ["CLM-00004", "1", "PX-500", "1", "600.00", "600.00", "500.00", "N", ""],
    ["CLM-00004", "2", "PX-501", "1", "245.75", "245.75", "200.00", "N", ""],
    ["CLM-00005", "1", "PX-120", "1", "99.00", "99.00", "0.00", "N", ""],
    ["CLM-00007", "1", "PX-700", "2", "1000.00", "2000.00", "1800.00", "N", "Surgery, 2 units"],
    [" CLM-00007", "2", "PX-701", "4", "100.00", "400.00", "360.00", "N", ""],
    ["CLM-00008", "1", "PX-120", "1", "60.00", "60.00", "60.00", "N", ""],
    ["CLM-00009", "1", "PX-900", "1", "50.30", "50.30", "55.00", "N", "Overpaid"],
    ["CLM-00009", "2", "PX-901", "1", "25.00", "25.00", "25.00", "N", ""],
    ["CLM-00010", "1", "PX-950", "3", "12.505", "37.50", "30.00", "N", "Unit price to 3 dp"],
    ["CLM-00011", "1", "PX-960", "0", "40.00", "0.00", "0.00", "N", "Zero quantity"],
    ["CLM-00012", "1", "PX-120", "1", "500.00", "500.00", "450.00", "N", ""],
    ["CLM-00012", "2", "PX-121", "1", "75.00", "75.00", "75.00", "Y", "Voided line"],
    ["CLM-00012-A", "1", "PX-120", "1", "25.00", "25.00", "25.00", "N", "Resubmission"],
    ["CLM-00014", "1", "PX-980", "4", "125.125", "500.50", "400.00", "N", ""],
    ["CLM-00014", "2", "PX-981", "1", "499.50", "499.50", "400.00", "N", ""],
    ["CLM-00015", "1", "PX-120", "1", "88.00", "88.00", "88.00", "N", ""],
    ["CLM-09999", "1", "PX-120", "1", "10.00", "10.00", "10.00", "N", "No claim header"],
]

FLAGSHIP_SOURCES = {"patients": PATIENTS, "encounters": ENCOUNTERS, "claims": CLAIMS, "claim_lines": CLAIM_LINES}

# =============================================================================== flagship DOMD content

OBJECTS = [
    ["Object ID", "Object Name", "Target Table", "Grain", "Business Key", "Write Strategy", "Source IDs"],
    ["O01", "Curated Encounter", "curated_encounter", "one row per encounter_id", "encounter_id", "merge on encounter_id", "S01, S02"],
    ["O02", "Curated Claim Reconciliation", "curated_claim_reconciliation", "one row per claim_id", "claim_id", "merge on claim_id", "S03, S04"],
]

SOURCES = [
    ["Source ID", "File Name", "Bronze Table", "Description", "Row Grain", "Source Key"],
    ["S01", "patients.csv", "patients", "Fictional patient register", "one row per patient", "patient_id"],
    ["S02", "encounters.csv", "encounters", "Fictional clinic visits", "one row per encounter", "encounter_id"],
    ["S03", "claims.csv", "claims", "Fictional claim headers", "one row per claim", "claim_id"],
    ["S04", "claim_lines.csv", "claim_lines", "Fictional claim service lines", "one row per claim line", "claim_id + line_number"],
]

SOURCE_FIELDS = [
    ["Table", "Column", "Bronze Type", "Description"],
    ["patients", "patient_id", "string", "Patient identifier, 'P' plus four digits with leading zeros"],
    ["patients", "first_name", "string", "Given name; may contain quotes"],
    ["patients", "last_name", "string", "Family name; may contain apostrophes or commas"],
    ["patients", "birth_date", "string", "Date of birth, yyyy-MM-dd"],
    ["patients", "sex_code", "string", "F, M or X"],
    ["patients", "postal_code", "string", "Five-character postal code; keep leading zeros"],
    ["patients", "is_deleted", "string", "Y when the record is soft-deleted"],
    ["encounters", "encounter_id", "string", "Encounter identifier; may carry a hyphenated suffix"],
    ["encounters", "patient_id", "string", "Patient identifier; may carry surrounding spaces or be blank"],
    ["encounters", "facility_code", "string", "Facility code"],
    ["encounters", "encounter_date", "string", "Encounter start date, yyyy-MM-dd"],
    ["encounters", "discharge_date", "string", "Discharge date, yyyy-MM-dd; blank when not discharged"],
    ["encounters", "encounter_type_code", "string", "Visit type code; case is not controlled"],
    ["encounters", "chief_complaint", "string", "Free text; may contain commas, quotes and units"],
    ["encounters", "is_deleted", "string", "Y when the record is soft-deleted"],
    ["claims", "claim_id", "string", "Claim identifier; may carry surrounding spaces or a resubmission suffix"],
    ["claims", "encounter_id", "string", "Encounter the claim bills for"],
    ["claims", "payer_code", "string", "Payer code"],
    ["claims", "claim_date", "string", "Claim date, yyyy-MM-dd"],
    ["claims", "claim_status", "string", "PAID, PARTIAL, DENIED, PENDING or VOID"],
    ["claims", "billed_total_reported", "string", "Header billed total as sent by the payer system; may contain thousands separators"],
    ["claims", "currency_code", "string", "Always USD in this extract"],
    ["claim_lines", "claim_id", "string", "Claim identifier; may carry surrounding spaces"],
    ["claim_lines", "line_number", "string", "Line sequence within the claim"],
    ["claim_lines", "procedure_code", "string", "Fictional procedure code"],
    ["claim_lines", "quantity", "string", "Units billed, whole number"],
    ["claim_lines", "unit_price", "string", "Price per unit; up to three decimal places"],
    ["claim_lines", "billed_amount", "string", "Line billed amount, two decimal places"],
    ["claim_lines", "paid_amount", "string", "Line paid amount, two decimal places"],
    ["claim_lines", "is_void", "string", "Y when the line is voided"],
    ["claim_lines", "line_note", "string", "Free text; may contain commas and quotes"],
]

MAP_HEADER = ["Object ID", "Target Field", "Data Type", "Length", "Required (Y/N)", "Unique (Y/N)", "Source Table", "Source Field",
              "Transformation", "Join / Filter Condition", "Rule ID"]
MAPPINGS = [
    MAP_HEADER,
    ["O01", "encounter_id", "string", 12, "Y", "Y", "encounters", "encounter_id", "Trim surrounding spaces", "encounters.is_deleted <> 'Y'", "O01-R01"],
    ["O01", "encounter_key", "string", 20, "Y", "Y", "encounters", "facility_code; encounter_id", "facility_code + ':' + encounter_id (both trimmed)", "", "O01-R02"],
    ["O01", "patient_id", "string", 5, "N", "N", "encounters", "patient_id", "Trim surrounding spaces; null when blank", "", "O01-R03"],
    ["O01", "patient_full_name", "string", 80, "N", "N", "patients", "last_name; first_name", "last_name + ', ' + first_name from the matched patient", "trim(encounters.patient_id) = patients.patient_id and patients.is_deleted <> 'Y'", "O01-R04"],
    ["O01", "patient_age_years", "integer", None, "N", "N", "patients", "birth_date", "Whole years from birth_date to encounter_date", "", "O01-R05"],
    ["O01", "encounter_date", "date", None, "Y", "N", "encounters", "encounter_date", "Cast yyyy-MM-dd to date", "", "O01-R01"],
    ["O01", "encounter_type_code", "string", 3, "Y", "N", "encounters", "encounter_type_code", "Upper-case and trim; codes other than IP, OP, ER become UNK", "", "O01-R06"],
    ["O01", "is_inpatient", "string", 1, "Y", "N", "encounters", "encounter_type_code", "Y when the normalized type code is IP, else N", "", "O01-R06"],
    ["O01", "length_of_stay_days", "integer", None, "N", "N", "encounters", "encounter_date; discharge_date", "Days from encounter_date to discharge_date for IP encounters with a discharge date", "", "O01-R07"],
    ["O01", "patient_match_flag", "string", 1, "Y", "N", "patients", "patient_id", "Y when a non-deleted patient matched, else N", "", "O01-R04"],
    ["O01", "chief_complaint", "string", 200, "N", "N", "encounters", "chief_complaint", "Copy unchanged", "", "O01-R08"],
    ["O01", "source_system", "string", 10, "Y", "N", "N/A", "N/A", "Constant 'SYNTH_EHR'", "", "O01-R09"],
    ["O02", "claim_id", "string", 12, "Y", "Y", "claims", "claim_id", "Trim surrounding spaces", "claims.claim_status <> 'VOID'", "O02-R01"],
    ["O02", "encounter_id", "string", 12, "N", "N", "claims", "encounter_id", "Trim surrounding spaces", "", "O02-R01"],
    ["O02", "payer_code", "string", 6, "Y", "N", "claims", "payer_code", "Copy unchanged", "", "O02-R01"],
    ["O02", "claim_status", "string", 8, "Y", "N", "claims", "claim_status", "Copy unchanged", "", "O02-R01"],
    ["O02", "line_count", "integer", None, "Y", "N", "claim_lines", "line_number", "Count of non-void lines for the claim; 0 when none", "trim(claim_lines.claim_id) = trim(claims.claim_id) and claim_lines.is_void <> 'Y'", "O02-R02"],
    ["O02", "billed_amount_total", "decimal(12,2)", None, "Y", "N", "claim_lines", "billed_amount", "Sum of non-void line billed_amount; 0.00 when none", "", "O02-R03"],
    ["O02", "paid_amount_total", "decimal(12,2)", None, "Y", "N", "claim_lines", "paid_amount", "Sum of non-void line paid_amount; 0.00 when none", "", "O02-R03"],
    ["O02", "outstanding_amount", "decimal(12,2)", None, "Y", "N", "N/A", "N/A", "billed_amount_total - paid_amount_total", "", "O02-R04"],
    ["O02", "header_billed_total", "decimal(12,2)", None, "Y", "N", "claims", "billed_total_reported", "Remove thousands separators, cast to decimal(12,2)", "", "O02-R05"],
    ["O02", "reconciliation_status", "string", 8, "Y", "N", "N/A", "N/A", "BALANCED when header_billed_total = billed_amount_total, else MISMATCH", "", "O02-R05"],
    ["O02", "exception_line_count", "integer", None, "Y", "N", "claim_lines", "quantity; unit_price; billed_amount; paid_amount", "Count of non-void lines that break line rule O02-R06", "", "O02-R06"],
    ["O02", "has_line_exception", "string", 1, "Y", "N", "N/A", "N/A", "Y when exception_line_count > 0, else N", "", "O02-R06"],
    ["O02", "currency_code", "string", 3, "Y", "N", "claims", "currency_code", "Copy unchanged", "", "O02-R01"],
]

JOINS = [
    ["Object ID", "Left Table", "Right Table", "Join Type", "Condition", "Expected Cardinality", "Filters"],
    ["O01", "encounters", "patients", "left", "trim(encounters.patient_id) = patients.patient_id", "many-to-one",
     "encounters.is_deleted <> 'Y'; patients.is_deleted <> 'Y' (applied to the patient side before joining)"],
    ["O02", "claims", "claim_lines", "left, after aggregating lines to one row per claim", "trim(claims.claim_id) = trim(claim_lines.claim_id)",
     "one-to-many before aggregation", "claims.claim_status <> 'VOID'; claim_lines.is_void <> 'Y'"],
]

RULES = [
    ["Rule ID", "Object ID", "Checked At (source/target)", "Rule"],
    ["O01-R01", "O01", "target", "One row per encounter_id. Exclude encounters with is_deleted = 'Y'. encounter_id is trimmed, unique and never null."],
    ["O01-R02", "O01", "target", "encounter_key is the trimmed facility_code, a colon, and the trimmed encounter_id, for example FAC01:ENC-0001."],
    ["O01-R03", "O01", "target", "patient_id is encounters.patient_id with surrounding spaces removed. A blank value becomes null."],
    ["O01-R04", "O01", "target", "Match the trimmed patient_id to patients that are not soft-deleted. When matched, patient_full_name is 'last_name, first_name' and patient_match_flag is Y. When not matched (unknown, blank or deleted patient), the patient fields are null and patient_match_flag is N. The encounter is kept either way."],
    ["O01-R05", "O01", "target", "patient_age_years is the number of whole years from birth_date to encounter_date: the year difference, minus one if the encounter's month and day come before the birth month and day. A 29 February birthday counts as reached only on 29 February. Null when no patient matched."],
    ["O01-R06", "O01", "target", "encounter_type_code is upper-cased and trimmed. Valid codes are IP, OP and ER; any other value becomes UNK. is_inpatient is Y only for IP."],
    ["O01-R07", "O01", "target", "length_of_stay_days is discharge_date minus encounter_date in days, only when the normalized type is IP and discharge_date is present. Same-day discharge is 0. Otherwise null."],
    ["O01-R08", "O01", "target", "chief_complaint is copied exactly as received, including commas, quotes and units."],
    ["O01-R09", "O01", "target", "source_system is always 'SYNTH_EHR'."],
    ["O02-R01", "O02", "target", "One row per claim_id. Exclude claims with claim_status = 'VOID'. claim_id and encounter_id are trimmed. Claims with a resubmission suffix (for example -A) are separate claims. Claims are kept even if their encounter is not in O01."],
    ["O02-R02", "O02", "source", "Match lines to claims on trimmed claim_id. Ignore voided lines (is_void = 'Y') and lines whose claim is void or absent. line_count is the number of remaining lines; a claim with no lines has 0."],
    ["O02-R03", "O02", "source", "Aggregate lines to one row per claim before joining to the claim header. billed_amount_total and paid_amount_total are exact decimal sums of the remaining lines, two decimal places; 0.00 when there are none. Never use floating point."],
    ["O02-R04", "O02", "target", "outstanding_amount = billed_amount_total - paid_amount_total. It can be negative."],
    ["O02-R05", "O02", "target", "header_billed_total is billed_total_reported with thousands separators removed, as decimal(12,2). reconciliation_status is BALANCED when header_billed_total equals billed_amount_total, otherwise MISMATCH."],
    ["O02-R06", "O02", "source", "Line rule, checked on each non-void claim line before aggregation: a line is an exception when quantity <= 0, or paid_amount > billed_amount, or billed_amount differs from quantity x unit_price rounded half-up to two decimals. exception_line_count counts such lines per claim; has_line_exception is Y when it is above zero."],
]

QA_SCENARIOS = [
    ["Scenario ID", "Object ID", "Rule IDs", "What to check"],
    ["QS-01", "O01", "O01-R01", "Exactly one curated row per non-deleted encounter; no null or duplicate encounter_id."],
    ["QS-02", "O01", "O01-R03, O01-R04", "Encounters whose patient_id has surrounding spaces still match their patient."],
    ["QS-03", "O01", "O01-R04", "Encounters for unknown, blank or soft-deleted patients are kept with null patient fields and flag N."],
    ["QS-04", "O01", "O01-R05", "Ages around birthdays, including a 29 February birthday, follow the whole-year rule."],
    ["QS-05", "O01", "O01-R06, O01-R07", "Type codes are normalized; length of stay only for discharged inpatient encounters."],
    ["QS-06", "O02", "O02-R01", "Exactly one row per non-void claim, including claims with no lines and resubmitted claims."],
    ["QS-07", "O02", "O02-R02, O02-R03", "Totals equal the exact sum of non-void lines; voided lines and lines without a claim header are ignored."],
    ["QS-08", "O02", "O02-R05", "Header totals with thousands separators are parsed; mismatching headers are flagged, not corrected."],
    ["QS-09", "O02", "O02-R06", "Line exceptions are found on the lines themselves, including inside claims whose totals balance."],
]

LINEAGE = [
    ["Object ID", "Target Field", "Source Chain"],
    ["O01", "patient_full_name", "patients.last_name, patients.first_name via trim(encounters.patient_id)"],
    ["O01", "patient_age_years", "patients.birth_date and encounters.encounter_date"],
    ["O01", "encounter_key", "encounters.facility_code and encounters.encounter_id"],
    ["O02", "billed_amount_total", "sum(claim_lines.billed_amount) over non-void lines"],
    ["O02", "paid_amount_total", "sum(claim_lines.paid_amount) over non-void lines"],
    ["O02", "reconciliation_status", "claims.billed_total_reported compared with billed_amount_total"],
    ["O02", "has_line_exception", "claim_lines.quantity, unit_price, billed_amount, paid_amount"],
]

README_FLAGSHIP = [
    ["Data Object Mapping Document: fictional clinic encounters and claims"],
    ["All people, facilities, payers, codes and values are invented for testing."],
    ["Sheets: Objects (object inventory), Sources (source inventory), Source_Fields, Mappings (one row per target field, all objects),"],
    ["Joins, Rules (with the grain each rule is checked at), QA_Scenarios and Lineage."],
]

# =============================================================================== alternate dataset
# Same two objects and grains, five sources, one grouped-header mapping sheet per object and a lookup sheet.

MEMBERS = [
    ["member_id", "given_name", "family_name", "dob", "record_status"],
    ["M-101", "Nell", "Brightwater", "1984-02-11", "ACTIVE"],
    ["M-102", "Oren", "Kestrel", "1979-09-30", "ACTIVE"],
    ["M-103", "Pia", "Saltmarsh", "2001-12-24", "ACTIVE"],
    ["M-104", "Quin", "Harrow", "1966-05-17", "DELETED"],
    ["M-105", "Rue", "Fallowmere", "1993-03-03", "ACTIVE"],
    ["M-106", "Sol", "Thistledown, III", "1958-11-11", "ACTIVE"],
    ["M-107", "Tam", "Underhill", "2012-07-07", "ACTIVE"],
]

VISIT_TYPES = [
    ["visit_type", "description"],
    ["IP", "Inpatient"],
    ["OP", "Outpatient"],
    ["ER", "Emergency"],
    ["TH", "Telehealth"],
]

VISITS = [
    ["visit_id", "member_ref", "visit_type", "admit_dt", "discharge_dt", "site", "notes", "record_status"],
    ["V-2001", "M-101", "IP", "2026-04-01", "2026-04-04", "SITE-N", "Observation, 3 nights", "ACTIVE"],
    ["V-2002", "M-102", "OP", "2026-04-02", "", "SITE-S", "Routine", "ACTIVE"],
    ["V-2003", " M-103", "TH", "2026-04-03", "", "SITE-V", 'Video call, "audio only"', "ACTIVE"],
    ["V-2004", "M-104", "ER", "2026-04-04", "", "SITE-N", "Deleted member", "ACTIVE"],
    ["V-2005", "M-105", "ZZ", "2026-04-05", "", "SITE-S", "Type not in lookup", "ACTIVE"],
    ["V-2006", "M-106", "IP", "2026-04-06", "", "SITE-N", "Still admitted", "ACTIVE"],
    ["V-2007", "M-107", "er", "2026-04-07", "", "SITE-S", "Lowercase type", "ACTIVE"],
    ["V-2008", "M-101", "OP", "2026-04-08", "", "SITE-N", "Cancelled visit", "DELETED"],
    ["V-2009", "M-199", "OP", "2026-04-09", "", "SITE-S", "Unknown member", "ACTIVE"],
    ["V-2010-R", "M-105", "IP", "2026-04-10", "2026-04-10", "SITE-N", "Same-day, re-registered", "ACTIVE"],
]

CLAIM_HEADERS = [
    ["claim_no", "visit_id", "payer", "status", "total_billed_reported"],
    ["AC-501", "V-2001", "PLAN-X", "PAID", "960.00"],
    ["AC-502", "V-2002", "PLAN-Y", "PAID", "120.00"],
    ["AC-503", "V-2003", "PLAN-X", "VOID", "45.00"],
    ["AC-504 ", "V-2005", "PLAN-Y", "DENIED", "210.00"],
    ["AC-505", "V-2006", "PLAN-X", "PENDING", "0.00"],
    ["AC-506", "V-2007", "PLAN-Y", "PAID", "33.34"],
    ["AC-507", "V-2010-R", "PLAN-X", "PAID", "1,250.00"],
    ["AC-508", "V-2002", "PLAN-Y", "PARTIAL", "80.00"],
]

CLAIM_DETAILS = [
    ["claim_no", "seq", "service_code", "units", "rate", "charge", "payment", "void_ind"],
    ["AC-501", "1", "SV-10", "3", "300.00", "900.00", "800.00", "N"],
    ["AC-501", "2", "SV-11", "2", "30.00", "60.00", "60.00", "N"],
    ["AC-502", "1", "SV-20", "1", "120.00", "120.00", "120.00", "N"],
    ["AC-503", "1", "SV-30", "1", "45.00", "45.00", "0.00", "N"],
    ["AC-504", "1", "SV-40", "2", "105.00", "210.00", "0.00", "N"],
    ["AC-506", "1", "SV-60", "3", "11.115", "33.34", "33.34", "N"],
    [" AC-507", "1", "SV-70", "1", "1250.00", "1250.00", "1300.00", "N"],
    ["AC-507", "2", "SV-71", "1", "50.00", "50.00", "50.00", "Y"],
    ["AC-508", "1", "SV-80", "1", "70.00", "70.00", "70.00", "N"],
    ["AC-508", "2", "SV-81", "-1", "10.00", "10.00", "0.00", "N"],
]

ALT_SOURCES = {"members": MEMBERS, "visits": VISITS, "visit_types": VISIT_TYPES, "claim_headers": CLAIM_HEADERS, "claim_details": CLAIM_DETAILS}

ALT_OBJECTS = [
    ["Object ID", "Object Name", "Target Table", "Grain", "Business Key", "Mapping Sheet"],
    ["O01", "Curated Encounter", "curated_encounter", "one row per visit (encounter_id)", "encounter_id", "O01 Mapping"],
    ["O02", "Curated Claim Reconciliation", "curated_claim_reconciliation", "one row per claim (claim_id)", "claim_id", "O02 Mapping"],
]

ALT_SOURCE_REGISTER = [
    ["Source ID", "File Name", "Bronze Table", "Description"],
    ["A1", "members.csv", "members", "Fictional plan members"],
    ["A2", "visits.csv", "visits", "Fictional visits"],
    ["A3", "visit_types.csv", "visit_types", "Visit type lookup (mirrors the Lookups sheet)"],
    ["A4", "claim_headers.csv", "claim_headers", "Fictional claim headers"],
    ["A5", "claim_details.csv", "claim_details", "Fictional claim service lines"],
]

ALT_BANDS = ["TARGET", None, None, None, "BRONZE", None, "SOURCE", None, "TRANSFORMATION", None, "JOIN / FILTER"]
ALT_COLS = ["Target Field", "Data Type", "Required (Y/N)", "Unique (Y/N)", "Bronze Table", "Bronze Column", "Source Table", "Source Field",
            "Transformation", "Rule ID", "Join / Filter Condition"]
ALT_MAP_O01 = [
    ["encounter_id", "string", "Y", "Y", "visits", "visit_id", "visits", "visit_id", "Trim surrounding spaces", "A1-R01", "visits.record_status = 'ACTIVE'"],
    ["patient_id", "string", "N", "N", "visits", "member_ref", "visits", "member_ref", "Trim; null when blank", "A1-R02", ""],
    ["patient_name", "string", "N", "N", "members", "family_name", "members", "family_name; given_name", "family_name + ', ' + given_name from the matched member", "A1-R02", "trim(visits.member_ref) = members.member_id and members.record_status = 'ACTIVE'"],
    ["encounter_date", "date", "Y", "N", "visits", "admit_dt", "visits", "admit_dt", "Cast yyyy-MM-dd to date", "A1-R01", ""],
    ["encounter_type_desc", "string", "Y", "N", "visit_types", "description", "visit_types", "description", "Look up upper(trim(visit_type)) in the visit type lookup; 'Unknown' when absent", "A1-R03", "upper(trim(visits.visit_type)) = visit_types.visit_type"],
    ["length_of_stay_days", "integer", "N", "N", "visits", "discharge_dt", "visits", "admit_dt; discharge_dt", "Days from admit_dt to discharge_dt when both present", "A1-R04", ""],
    ["patient_match_flag", "string", "Y", "N", "members", "member_id", "members", "member_id", "Y when an active member matched, else N", "A1-R02", ""],
    ["source_system", "string", "Y", "N", "N/A", "N/A", "N/A", "N/A", "Constant 'SYNTH_PLAN'", "A1-R05", ""],
]
ALT_MAP_O02 = [
    ["claim_id", "string", "Y", "Y", "claim_headers", "claim_no", "claim_headers", "claim_no", "Trim surrounding spaces", "A2-R01", "claim_headers.status <> 'VOID'"],
    ["encounter_id", "string", "N", "N", "claim_headers", "visit_id", "claim_headers", "visit_id", "Trim surrounding spaces", "A2-R01", ""],
    ["line_count", "integer", "Y", "N", "claim_details", "seq", "claim_details", "seq", "Count of non-void lines; 0 when none", "A2-R02", "trim(claim_details.claim_no) = trim(claim_headers.claim_no) and claim_details.void_ind <> 'Y'"],
    ["billed_amount_total", "decimal(12,2)", "Y", "N", "claim_details", "charge", "claim_details", "charge", "Sum of non-void charge; 0.00 when none", "A2-R02", ""],
    ["paid_amount_total", "decimal(12,2)", "Y", "N", "claim_details", "payment", "claim_details", "payment", "Sum of non-void payment; 0.00 when none", "A2-R02", ""],
    ["outstanding_amount", "decimal(12,2)", "Y", "N", "N/A", "N/A", "N/A", "N/A", "billed_amount_total - paid_amount_total", "A2-R03", ""],
    ["reconciliation_status", "string", "Y", "N", "claim_headers", "total_billed_reported", "claim_headers", "total_billed_reported", "BALANCED when the header total (thousands separators removed) equals billed_amount_total, else MISMATCH", "A2-R03", ""],
    ["has_line_exception", "string", "Y", "N", "claim_details", "units", "claim_details", "units; rate; charge; payment", "Y when any non-void line breaks rule A2-R04", "A2-R04", ""],
]
ALT_LOOKUPS = [["Lookup Name", "Code", "Description"]] + [["visit_type", c, d] for c, d in VISIT_TYPES[1:]]
ALT_RULES = [
    ["Rule ID", "Object ID", "Checked At", "Rule"],
    ["A1-R01", "O01", "target", "One row per visit_id. Exclude visits whose record_status is DELETED."],
    ["A1-R02", "O01", "target", "Match the trimmed member_ref to ACTIVE members. Matched: patient_name is 'family_name, given_name' and patient_match_flag is Y. Not matched: patient fields null, flag N; the visit is kept."],
    ["A1-R03", "O01", "target", "encounter_type_desc comes from the visit type lookup (the Lookups sheet and visit_types.csv hold the same values), matching upper(trim(visit_type)); 'Unknown' when the code is not in the lookup."],
    ["A1-R04", "O01", "target", "length_of_stay_days is discharge_dt minus admit_dt in days when both are present (same day is 0); otherwise null."],
    ["A1-R05", "O01", "target", "source_system is always 'SYNTH_PLAN'."],
    ["A2-R01", "O02", "target", "One row per claim_no, trimmed. Exclude claims with status VOID."],
    ["A2-R02", "O02", "source", "Aggregate non-void lines (void_ind <> 'Y') to one row per trimmed claim_no before joining. Totals are exact decimal sums, 0.00 when there are no lines."],
    ["A2-R03", "O02", "target", "outstanding_amount = billed_amount_total - paid_amount_total. reconciliation_status compares total_billed_reported (thousands separators removed) with billed_amount_total."],
    ["A2-R04", "O02", "source", "Line rule on each non-void line before aggregation: an exception when units <= 0, or payment > charge, or charge differs from units x rate rounded half-up to two decimals."],
]
ALT_QA = [
    ["Scenario ID", "Object ID", "Rule IDs", "What to check"],
    ["AQ-01", "O01", "A1-R01", "One row per active visit, including suffixed visit IDs."],
    ["AQ-02", "O01", "A1-R03", "Lookup descriptions, including lower-case codes and codes missing from the lookup."],
    ["AQ-03", "O02", "A2-R02, A2-R04", "Totals from non-void lines only; line exceptions found before aggregation."],
]

# =============================================================================== writers


def csv_bytes(rows: list[list]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def write_csvs(folder: Path, tables: dict[str, list[list]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        (folder / f"{name}.csv").write_bytes(csv_bytes(rows))


def _sheet(wb: Workbook, title: str, rows: list[list], header_row: int = 1) -> None:
    ws = wb.create_sheet(title)
    for r in rows:
        ws.append(r)
    for cell in ws[header_row]:
        cell.font = HEAD
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    for col in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 70)


def _grouped(wb: Workbook, title: str, bands: list, cols: list[str], rows: list[list]) -> None:
    ws = wb.create_sheet(title)
    ws.append(bands)
    ws.append(cols)
    for r in rows:
        ws.append(r)
    start = None
    for i, b in enumerate(bands + ["__end__"], start=1):
        if b is not None:
            if start is not None and i - 1 > start:
                ws.merge_cells(start_row=1, start_column=start, end_row=1, end_column=i - 1)
            start = i
    for c in ws[1]:
        c.font, c.fill, c.alignment = HEAD, BAND, Alignment(horizontal="center")
    for c in ws[2]:
        c.font = HEAD
    ws.freeze_panes = "A3"
    for col in ws.iter_cols(min_row=2):
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)


def flagship_workbook(path: Path, *, objects=OBJECTS, sources=SOURCES, mappings=MAPPINGS, joins=JOINS, rules=RULES,
                      include_objects: bool = True) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Read_Me", README_FLAGSHIP)
    if include_objects:
        _sheet(wb, "Objects", objects)
    _sheet(wb, "Sources", sources)
    _sheet(wb, "Source_Fields", SOURCE_FIELDS)
    _sheet(wb, "Mappings", mappings)
    _sheet(wb, "Joins", joins)
    _sheet(wb, "Rules", rules)
    _sheet(wb, "QA_Scenarios", QA_SCENARIOS)
    _sheet(wb, "Lineage", LINEAGE)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def alternate_workbook(path: Path) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Object Register", ALT_OBJECTS)
    _sheet(wb, "Source Register", ALT_SOURCE_REGISTER)
    _grouped(wb, "O01 Mapping", ALT_BANDS, ALT_COLS, ALT_MAP_O01)
    _grouped(wb, "O02 Mapping", ALT_BANDS, ALT_COLS, ALT_MAP_O02)
    _sheet(wb, "Lookups", ALT_LOOKUPS)
    _sheet(wb, "Business Rules", ALT_RULES)
    _sheet(wb, "QA Scenarios", ALT_QA)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


# =============================================================================== negative and scope cases


def _edit(rows: list[list], match: dict[int, str], col: int, value: str) -> list[list]:
    out = copy.deepcopy(rows)
    for r in out[1:]:
        if all(r[k] == v for k, v in match.items()):
            r[col] = value
    return out


def _drop_column(rows: list[list], name: str) -> list[list]:
    i = rows[0].index(name)
    return [r[:i] + r[i + 1:] for r in rows]


def negative_cases() -> dict[str, dict]:
    """One fault per case, each a copy of the flagship. Descriptions say what was changed, not what should happen."""
    cases: dict[str, dict] = {}

    def case(name: str, change: str, *, sources=None, workbook=None, rename=None):
        src = copy.deepcopy(FLAGSHIP_SOURCES)
        src.update(sources or {})
        cases[name] = {"change": change, "sources": src, "workbook": workbook or {}, "rename": rename or {}}

    case("n01_missing_column", "claim_lines.csv has no paid_amount column",
         sources={"claim_lines": _drop_column(CLAIM_LINES, "paid_amount")})
    case("n02_duplicate_key", "encounters.csv repeats ENC-0002 with a different date and type",
         sources={"encounters": ENCOUNTERS + [["ENC-0002", "P0002", "FAC02", "2026-03-04", "", "ER", "Same ID, second record", "N"]]})
    broken = copy.deepcopy(MAPPINGS)
    for r in broken:
        if r[1] == "patient_full_name":
            r[9] = "trim(encounters.pat_id) = patients.patient_id and patients.is_deleted <> 'Y'"
    case("n03_broken_join_key", "the patient join condition names encounters.pat_id, which does not exist", workbook={"mappings": broken})
    case("n04_bad_decimal", "one claim line's billed_amount is '1O0.00' (letter O instead of zero)",
         sources={"claim_lines": _edit(CLAIM_LINES, {0: "CLM-00001", 1: "3"}, 5, "1O0.00")})
    amb_rules = copy.deepcopy(RULES)
    for r in amb_rules:
        if r[0] == "O02-R01":
            r[3] = ("One row per claim_id. Exclude claims with claim_status = 'VOID'. claim_id and encounter_id are trimmed. "
                    "REQUIRES_HUMAN_CLARIFICATION: when a claim has a resubmission (suffix -A), it is not decided whether the original claim "
                    "is superseded, kept, or merged with the resubmission.")
    case("n05_ambiguous_rule", "rule O02-R01 leaves resubmitted-claim handling to a person (REQUIRES_HUMAN_CLARIFICATION)", workbook={"rules": amb_rules})
    lines = _edit(CLAIM_LINES, {0: "CLM-00002", 1: "1"}, 3, "2")
    lines = _edit(lines, {0: "CLM-00002", 1: "1"}, 4, "70.00")
    case("n06_line_rule_violation", "claim CLM-00002's single line bills 150.00 for 2 x 70.00, while the header total still agrees with the line",
         sources={"claim_lines": lines})
    case("n07_workbook_csv_mismatch", "the workbook declares claim_lines.csv but the upload contains claim_line.csv", rename={"claim_lines": "claim_line"})
    case("n08_null_key", "one claim header has a blank claim_id", sources={"claims": _edit(CLAIMS, {0: "CLM-00008"}, 0, "")})
    return cases


def scope_cases() -> dict[str, dict]:
    o3_objects = OBJECTS + [["O03", "Curated Patient", "curated_patient", "one row per patient_id", "patient_id", "merge on patient_id", "S01"]]
    o3_map = MAPPINGS + [
        ["O03", "patient_id", "string", 5, "Y", "Y", "patients", "patient_id", "Copy unchanged", "patients.is_deleted <> 'Y'", "O03-R01"],
        ["O03", "patient_full_name", "string", 80, "N", "N", "patients", "last_name; first_name", "last_name + ', ' + first_name", "", "O03-R01"],
    ]
    o3_rules = RULES + [["O03-R01", "O03", "target", "One row per non-deleted patient_id."]]
    one_objects = OBJECTS[:2]
    one_sources = SOURCES[:3]
    one_map = [MAP_HEADER] + [r for r in MAPPINGS[1:] if r[0] == "O01"]
    one_joins = JOINS[:2]
    one_rules = [RULES[0]] + [r for r in RULES[1:] if r[1] == "O01"]
    return {
        "s01_one_object": {"change": "the object inventory lists only O01; only its two sources are included",
                           "sources": {"patients": PATIENTS, "encounters": ENCOUNTERS},
                           "workbook": {"objects": one_objects, "sources": one_sources, "mappings": one_map, "joins": one_joins, "rules": one_rules}},
        "s02_three_objects": {"change": "the object inventory lists O01, O02 and O03", "sources": FLAGSHIP_SOURCES,
                              "workbook": {"objects": o3_objects, "mappings": o3_map, "rules": o3_rules}},
        "s03_no_object_inventory": {"change": "the workbook has no object inventory sheet", "sources": FLAGSHIP_SOURCES,
                                    "workbook": {"include_objects": False}},
    }


# =============================================================================== manifest


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def workbook_cells_sha256(path: Path) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    h = hashlib.sha256()
    for ws in wb.worksheets:
        h.update(ws.title.encode())
        for row in ws.iter_rows(values_only=True):
            h.update(json.dumps(row, default=str).encode())
    return h.hexdigest()


def manifest_entry(folder: Path, root: Path, kind: str, description: str) -> dict:
    files = []
    for p in sorted(folder.iterdir()):
        if p.suffix == ".csv":
            rows = p.read_bytes().decode("utf-8").count("\n") - 1
            files.append({"file": p.name, "sha256": sha256(p.read_bytes()), "data_rows": rows})
        elif p.suffix == ".xlsx":
            files.append({"file": p.name, "cells_sha256": workbook_cells_sha256(p)})
    return {"folder": folder.relative_to(root).as_posix(), "kind": kind, "description": description, "files": files}


def main(root: Path = ROOT) -> None:
    random.seed(SEED)  # no random values today; kept so any future filler stays reproducible
    fx = root / "sample-data"
    entries = []

    write_csvs(fx / "flagship", FLAGSHIP_SOURCES)
    flagship_workbook(fx / "flagship" / "domd.xlsx")
    entries.append(manifest_entry(fx / "flagship", root, "dataset",
                                  "Clinic encounters and claims: 4 sources, objects O01 and O02, single-header layout with one mapping sheet for all objects"))

    write_csvs(fx / "alternate", ALT_SOURCES)
    alternate_workbook(fx / "alternate" / "domd.xlsx")
    entries.append(manifest_entry(fx / "alternate", root, "dataset",
                                  "Plan visits and claims: 5 sources including a lookup table, objects O01 and O02, one grouped-header mapping sheet per object and a lookup sheet"))

    for name, c in negative_cases().items():
        folder = fx / "negative" / name
        if folder.exists():
            for p in folder.iterdir():
                p.unlink()
        srcs = {c["rename"].get(k, k): v for k, v in c["sources"].items()}
        write_csvs(folder, srcs)
        flagship_workbook(folder / "domd.xlsx", **c["workbook"])
        entries.append(manifest_entry(folder, root, "negative", c["change"]))

    for name, c in scope_cases().items():
        folder = fx / "scope_cases" / name
        if folder.exists():
            for p in folder.iterdir():
                p.unlink()
        write_csvs(folder, c["sources"])
        flagship_workbook(folder / "domd.xlsx", **c["workbook"])
        entries.append(manifest_entry(folder, root, "scope", c["change"]))

    manifest = {"generator": "scripts/generate_synthetic_fixtures.py", "seed": SEED,
                "note": "All data is fictional. Workbook hashes cover cell contents, because .xlsx files embed a save timestamp.",
                "fixtures": entries}
    (fx / "fixture_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(entries)} fixtures under {fx}")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT)
