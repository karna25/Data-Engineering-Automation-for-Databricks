"""Independent reference implementation of the alternate (library) fixture."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from .common import dec, q2, read_rows

AS_OF = dt.date(2026, 7, 1)
FEE_PER_DAY = dec("0.25")
O01_FIELDS = ["loan_id", "member_id", "member_name", "item_title", "item_type", "loan_date", "due_date", "return_date", "days_overdue", "late_fee"]
O02_FIELDS = ["member_id", "member_name", "tier_code", "loan_count", "open_loan_count", "total_late_fees"]


def build_o01(src: Path) -> list[dict]:
    members = {m["member_id"]: m for m in read_rows(src / "members.csv")}
    items = {i["item_id"]: i for i in read_rows(src / "items.csv")}
    out = []
    for ln in read_rows(src / "loans.csv"):
        m, it = members.get(ln["member_id"]), items.get(ln["item_id"])
        due = dt.date.fromisoformat(ln["due_date"])
        end = dt.date.fromisoformat(ln["return_date"]) if ln["return_date"] else AS_OF
        overdue = max((end - due).days, 0)
        fee = q2(min(overdue * FEE_PER_DAY, dec(it["replacement_cost"]))) if it else q2(dec("0"))
        out.append({"loan_id": ln["loan_id"], "member_id": ln["member_id"], "member_name": m["member_name"] if m else None,
                    "item_title": it["title"] if it else None, "item_type": it["item_type"] if it else None,
                    "loan_date": ln["loan_date"], "due_date": ln["due_date"], "return_date": ln["return_date"] or None,
                    "days_overdue": overdue, "late_fee": fee})
    return sorted(out, key=lambda r: r["loan_id"])


def build_o02(src: Path) -> list[dict]:
    loans = build_o01(src)
    out = []
    for m in read_rows(src / "members.csv"):
        mine = [x for x in loans if x["member_id"] == m["member_id"]]
        out.append({"member_id": m["member_id"], "member_name": m["member_name"], "tier_code": m["tier_code"],
                    "loan_count": len(mine), "open_loan_count": sum(1 for x in mine if x["return_date"] is None),
                    "total_late_fees": q2(sum((x["late_fee"] for x in mine), start=dec("0")))})
    return sorted(out, key=lambda r: r["member_id"])
