"""Independent reference implementation of flagship rules O01-R01..R09 and O02-R01..R06.

Written from the Rules sheet text, not from the fixture generator or any generated notebook.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .common import ZERO, age_years, dec, q2, read_rows

O01_FIELDS = ["encounter_id", "encounter_key", "patient_id", "patient_full_name", "patient_age_years", "encounter_date",
              "encounter_type_code", "is_inpatient", "length_of_stay_days", "patient_match_flag", "chief_complaint", "source_system"]
O02_FIELDS = ["claim_id", "encounter_id", "payer_code", "claim_status", "line_count", "billed_amount_total", "paid_amount_total",
              "outstanding_amount", "header_billed_total", "reconciliation_status", "exception_line_count", "has_line_exception",
              "currency_code"]


def build_o01(src: Path) -> list[dict]:
    patients = {p["patient_id"]: p for p in read_rows(src / "patients.csv") if p["is_deleted"] != "Y"}
    out = []
    for e in read_rows(src / "encounters.csv"):
        if e["is_deleted"] == "Y":
            continue
        pid = e["patient_id"].strip() or None
        p = patients.get(pid) if pid else None
        start = dt.date.fromisoformat(e["encounter_date"])
        end = dt.date.fromisoformat(e["discharge_date"]) if e["discharge_date"].strip() else None
        code = e["encounter_type_code"].strip().upper()
        code = code if code in {"IP", "OP", "ER"} else "UNK"
        out.append({
            "encounter_id": e["encounter_id"].strip(),
            "encounter_key": f"{e['facility_code'].strip()}:{e['encounter_id'].strip()}",
            "patient_id": pid,
            "patient_full_name": f"{p['last_name']}, {p['first_name']}" if p else None,
            "patient_age_years": age_years(dt.date.fromisoformat(p["birth_date"]), start) if p else None,
            "encounter_date": start.isoformat(),
            "encounter_type_code": code,
            "is_inpatient": "Y" if code == "IP" else "N",
            "length_of_stay_days": (end - start).days if code == "IP" and end else None,
            "patient_match_flag": "Y" if p else "N",
            "chief_complaint": e["chief_complaint"],
            "source_system": "SYNTH_EHR",
        })
    return sorted(out, key=lambda r: r["encounter_id"])


def line_is_exception(line: dict) -> bool:
    qty, price = dec(line["quantity"]), dec(line["unit_price"])
    billed, paid = dec(line["billed_amount"]), dec(line["paid_amount"])
    return qty <= 0 or paid > billed or billed != q2(qty * price)


def build_o02(src: Path) -> list[dict]:
    lines: dict[str, list[dict]] = {}
    for ln in read_rows(src / "claim_lines.csv"):
        if ln["is_void"] != "Y":
            lines.setdefault(ln["claim_id"].strip(), []).append(ln)
    out = []
    for c in read_rows(src / "claims.csv"):
        if c["claim_status"] == "VOID":
            continue
        cid = c["claim_id"].strip()
        mine = lines.get(cid, [])
        billed = q2(sum((dec(x["billed_amount"]) for x in mine), ZERO))
        paid = q2(sum((dec(x["paid_amount"]) for x in mine), ZERO))
        header = q2(dec(c["billed_total_reported"]))
        exc = sum(1 for x in mine if line_is_exception(x))
        out.append({
            "claim_id": cid, "encounter_id": c["encounter_id"].strip(), "payer_code": c["payer_code"], "claim_status": c["claim_status"],
            "line_count": len(mine), "billed_amount_total": billed, "paid_amount_total": paid, "outstanding_amount": q2(billed - paid),
            "header_billed_total": header, "reconciliation_status": "BALANCED" if header == billed else "MISMATCH",
            "exception_line_count": exc, "has_line_exception": "Y" if exc else "N", "currency_code": c["currency_code"],
        })
    return sorted(out, key=lambda r: r["claim_id"])
