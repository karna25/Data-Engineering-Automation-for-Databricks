"""Object-scoped contract retrieval: every DOMD row that belongs to one object, by key, without interpretation.

The contract is the structured context that Planning, Development and QA receive for an object. It is
copied from the workbook verbatim (sheet, row number, cell values) so that every rule stays traceable to
its source row, and it is hashed so prompts and manifests can cite the exact revision they used.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from openpyxl import load_workbook

from .intake import OBJECT_SHEETS, SOURCE_SHEETS, _canon, norm

HEADER_SEARCH_ROWS = 10
MAX_SHARED_ROWS = 200
TABLE_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
NOT_TABLES = {"n", "na", "none", "derived", "constant", "system"}
TABLE_COLUMNS = ("table", "child table", "parent table", "bronze table", "source table", "left table", "right table")


@dataclass
class SheetRows:
    sheet: str
    header: list[str]
    rows: list[dict]  # {"row": <1-based workbook row>, "values": {header: value}}


@dataclass
class ObjectContract:
    object_id: str
    workbook_sha256: str
    object: dict
    object_rows: list[SheetRows] = field(default_factory=list)  # rows that carry this object's ID
    source_rows: list[SheetRows] = field(default_factory=list)  # table-level rows for tables the object uses
    tables: list[str] = field(default_factory=list)
    clarifications: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True, default=str).encode()).hexdigest()


def _header(rows: list[tuple]) -> tuple[int, list[str]] | None:
    for i, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        cells = [norm(v) for v in row]
        if sum(1 for c in cells if c) >= 2 and ("object_id" in [_canon(c) for c in cells] or any(c in TABLE_COLUMNS for c in cells)
                                               or "code" in cells):
            return i, [str(v).strip() if v is not None else "" for v in row]
    return None


def _value(v) -> str | None:
    if v is None:
        return None
    return str(v).strip()


def extract_contract(workbook_path: Path, object_id: str, clarifications: list[dict] | None = None) -> ObjectContract:
    data = Path(workbook_path).read_bytes()
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    oid = object_id.strip()
    obj: dict = {}
    object_rows: list[SheetRows] = []
    table_sheets: list[tuple[str, list[str], list[tuple[int, tuple]]]] = []
    tables: set[str] = set()

    own_sheet = ""
    for ws in wb.worksheets:
        if norm(ws.title) in OBJECT_SHEETS:
            rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
            found = _header(rows)
            if found:
                canon = [_canon(norm(h)) for h in found[1]]
                if "object_id" in canon and "mapping_sheet" in canon:
                    for r in rows[found[0] + 1:]:
                        if _value(r[canon.index("object_id")]) == oid:
                            own_sheet = norm(_value(r[canon.index("mapping_sheet")]) or "")
    for ws in wb.worksheets:
        rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
        found = _header(rows)
        if not found:
            continue
        hi, header = found
        canon = [_canon(norm(h)) for h in header]
        body = [(hi + 2 + k, r) for k, r in enumerate(rows[hi + 1:]) if any(v not in (None, "") for v in r)]
        if "object_id" in canon:
            col = canon.index("object_id")
            mine = [(n, r) for n, r in body if col < len(r) and _value(r[col]) == oid]
            if not mine:
                continue
            recs = [{"row": n, "values": {h: _value(v) for h, v in zip(header, r) if h}} for n, r in mine]
            if norm(ws.title) in OBJECT_SHEETS:
                obj = {"sheet": ws.title, **recs[0]}
                continue
            object_rows.append(SheetRows(ws.title, [h for h in header if h], recs))
            for rec in recs:
                for h, v in rec["values"].items():
                    if v and norm(h) in TABLE_COLUMNS and TABLE_NAME.match(v.lower()) and v.lower() not in NOT_TABLES:
                        tables.add(v.lower())
        elif norm(ws.title) == own_sheet:
            # one mapping sheet per object (no object ID column): every row belongs to the object
            recs = [{"row": n, "values": {h: _value(v) for h, v in zip(header, r) if h}} for n, r in body]
            object_rows.append(SheetRows(ws.title, [h for h in header if h], recs))
            for rec in recs:
                for h, v in rec["values"].items():
                    if v and norm(h) in TABLE_COLUMNS and TABLE_NAME.match(v.lower()) and v.lower() not in NOT_TABLES:
                        tables.add(v.lower())
        else:
            table_sheets.append((ws.title, header, body))

    if not obj and object_rows:
        # No object inventory row (for example a workbook without an inventory sheet), but the person confirmed the ID
        # and other sheets carry rows for it. Say so rather than inventing an inventory entry.
        obj = {"sheet": None, "row": None, "values": {"object_id": oid},
               "note": "no object inventory row; the object ID was confirmed by a person and its rows come from other sheets"}
    if not obj:
        raise KeyError(f"object {oid} is not in the workbook's object inventory")

    # Source inventory rows map file names to Bronze tables; keep those the object's rows reference.
    source_rows: list[SheetRows] = []
    for title, header, body in table_sheets:
        cols = [i for i, h in enumerate(header) if norm(h) in TABLE_COLUMNS]
        keep = []
        for n, r in body:
            if any(i < len(r) and (_value(r[i]) or "").lower() in tables for i in cols):
                keep.append({"row": n, "values": {h: _value(v) for h, v in zip(header, r) if h}})
        if ("lookup" in norm(title) or norm(title) in SOURCE_SHEETS) and not keep:
            keep = [{"row": n, "values": {h: _value(v) for h, v in zip(header, r) if h}} for n, r in body]
        if keep:
            source_rows.append(SheetRows(title, [h for h in header if h], keep[:MAX_SHARED_ROWS]))

    return ObjectContract(object_id=oid, workbook_sha256=hashlib.sha256(data).hexdigest(), object=obj,
                          object_rows=object_rows, source_rows=source_rows, tables=sorted(tables),
                          clarifications=list(clarifications or []))
