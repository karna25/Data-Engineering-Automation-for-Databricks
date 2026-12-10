"""Independent reference implementation of the flagship contracts O01 and O02.

Written directly from the DOMD rules sheet, never from generated notebooks.
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .common import dec, q2, read_rows

O01_FIELDS = ["encounter_id", "patient_id", "patient_full_name", "patient_age_at_encounter", "patient_sex_code",
              "patient_postal_code", "patient_match_flag", "encounter_date", "encounter_type_code", "encounter_type_desc",
              "discharge_date", "length_of_stay_days", "provider_id", "provider_name", "facility_code", "facility_name"]
O02_FIELDS = ["claim_id", "encounter_id", "claim_date", "payer_code", "claim_status", "line_count", "billed_amount_total",
              "paid_amount_total", "billed_total_reported", "billed_variance", "reconciliation_status",
              "line_exception_count", "has_line_exception"]
TYPE_DESC = {"IP": "Inpatient", "OP": "Outpatient", "ER": "Emergency"}


def age_years(birth: dt.date, on: dt.date) -> int:
    years = on.year - birth.year
    if (on.month, on.day) < (birth.month, birth.day):
        years -= 1
    return years


def build_o01(src: Path) -> list[dict]:
    patients = {p["patient_id"]: p for p in read_rows(src / "patients.csv") if p["is_deleted"] != "Y"}
    out = []
    for e in read_rows(src / "encounters.csv"):
        if e["is_deleted"] == "Y":
            continue
        pid = e["patient_id"].strip()
        p = patients.get(pid)
        edate = dt.date.fromisoformat(e["encounter_date"])
        ddate = dt.date.fromisoformat(e["discharge_date"]) if e["discharge_date"] else None
        out.append({
            "encounter_id": e["encounter_id"],
            "patient_id": pid,
            "patient_full_name": f"{p['last_name']}, {p['first_name']}" if p else None,
            "patient_age_at_encounter": age_years(dt.date.fromisoformat(p["birth_date"]), edate) if p else None,
            "patient_sex_code": p["sex_code"] if p else None,
            "patient_postal_code": p["postal_code"] if p else None,
            "patient_match_flag": "Y" if p else "N",
            "encounter_date": edate.isoformat(),
            "encounter_type_code": e["encounter_type_code"],
            "encounter_type_desc": TYPE_DESC.get(e["encounter_type_code"], "Unknown"),
            "discharge_date": ddate.isoformat() if ddate else None,
            "length_of_stay_days": (ddate - edate).days if ddate else None,
            "provider_id": e["provider_id"],
            "provider_name": e["provider_name"],
            "facility_code": e["facility_code"],
            "facility_name": e["facility_name"],
        })
    return sorted(out, key=lambda r: r["encounter_id"])


def line_is_exception(line: dict) -> bool:
    qty = dec(line["quantity"])
    billed = dec(line["billed_amount"])
    paid = dec(line["paid_amount"])
    return paid > billed or billed != q2(qty * dec(line["unit_price"])) or qty <= 0


def build_o02(src: Path) -> list[dict]:
    lines_by_claim: dict[str, list[dict]] = {}
    for ln in read_rows(src / "claim_lines.csv"):
        if ln["is_void"] == "Y":
            continue
        lines_by_claim.setdefault(ln["claim_id"], []).append(ln)
    out = []
    for c in read_rows(src / "claims.csv"):
        if c["claim_status"] == "VOID":
            continue
        lines = lines_by_claim.get(c["claim_id"], [])
        billed = q2(sum((dec(x["billed_amount"]) for x in lines), start=dec("0")))
        paid = q2(sum((dec(x["paid_amount"]) for x in lines), start=dec("0")))
        reported = q2(dec(c["billed_total_reported"]))
        variance = q2(reported - billed)
        exceptions = sum(1 for x in lines if line_is_exception(x))
        out.append({
            "claim_id": c["claim_id"], "encounter_id": c["encounter_id"],
            "claim_date": dt.date.fromisoformat(c["claim_date"]).isoformat(),
            "payer_code": c["payer_code"], "claim_status": c["claim_status"],
            "line_count": len(lines), "billed_amount_total": billed, "paid_amount_total": paid,
            "billed_total_reported": reported, "billed_variance": variance,
            "reconciliation_status": "BALANCED" if variance == 0 else "VARIANCE",
            "line_exception_count": exceptions, "has_line_exception": "Y" if exceptions else "N",
        })
    return sorted(out, key=lambda r: r["claim_id"])
