"""Independent reference implementation of the alternate dataset rules A1-R01..R05 and A2-R01..R04."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .common import ZERO, dec, q2, read_rows

O01_FIELDS = ["encounter_id", "patient_id", "patient_name", "encounter_date", "encounter_type_desc", "length_of_stay_days",
              "patient_match_flag", "source_system"]
O02_FIELDS = ["claim_id", "encounter_id", "line_count", "billed_amount_total", "paid_amount_total", "outstanding_amount",
              "reconciliation_status", "has_line_exception"]


def build_o01(src: Path) -> list[dict]:
    members = {m["member_id"]: m for m in read_rows(src / "members.csv") if m["record_status"] == "ACTIVE"}
    types = {t["visit_type"]: t["description"] for t in read_rows(src / "visit_types.csv")}
    out = []
    for v in read_rows(src / "visits.csv"):
        if v["record_status"] == "DELETED":
            continue
        mid = v["member_ref"].strip() or None
        m = members.get(mid) if mid else None
        a = dt.date.fromisoformat(v["admit_dt"])
        d = dt.date.fromisoformat(v["discharge_dt"]) if v["discharge_dt"].strip() else None
        out.append({
            "encounter_id": v["visit_id"].strip(), "patient_id": mid,
            "patient_name": f"{m['family_name']}, {m['given_name']}" if m else None,
            "encounter_date": a.isoformat(), "encounter_type_desc": types.get(v["visit_type"].strip().upper(), "Unknown"),
            "length_of_stay_days": (d - a).days if d else None, "patient_match_flag": "Y" if m else "N", "source_system": "SYNTH_PLAN",
        })
    return sorted(out, key=lambda r: r["encounter_id"])


def _exception(x: dict) -> bool:
    units, rate, charge, pay = dec(x["units"]), dec(x["rate"]), dec(x["charge"]), dec(x["payment"])
    return units <= 0 or pay > charge or charge != q2(units * rate)


def build_o02(src: Path) -> list[dict]:
    lines: dict[str, list[dict]] = {}
    for x in read_rows(src / "claim_details.csv"):
        if x["void_ind"] != "Y":
            lines.setdefault(x["claim_no"].strip(), []).append(x)
    out = []
    for c in read_rows(src / "claim_headers.csv"):
        if c["status"] == "VOID":
            continue
        cid = c["claim_no"].strip()
        mine = lines.get(cid, [])
        billed = q2(sum((dec(x["charge"]) for x in mine), ZERO))
        paid = q2(sum((dec(x["payment"]) for x in mine), ZERO))
        out.append({
            "claim_id": cid, "encounter_id": c["visit_id"].strip(), "line_count": len(mine), "billed_amount_total": billed,
            "paid_amount_total": paid, "outstanding_amount": q2(billed - paid),
            "reconciliation_status": "BALANCED" if q2(dec(c["total_billed_reported"])) == billed else "MISMATCH",
            "has_line_exception": "Y" if any(_exception(x) for x in mine) else "N",
        })
    return sorted(out, key=lambda r: r["claim_id"])
