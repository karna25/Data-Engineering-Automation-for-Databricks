"""Unpaid, deterministic intake: inventory the upload and count curated objects without any model call.

Implements docs/platform/domd-format.md. Intake labels; it never interprets transformation prose.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

OBJECT_SHEETS = ("objects", "object list", "object inventory", "object register")
SOURCE_SHEETS = ("sources", "source list", "source inventory", "source register")
MAPPING_COMBINED = ("mappings", "mapping")
ALIASES: dict[str, tuple[str, ...]] = {
    "object_id": ("object id", "obj_id", "object", "obj id"),
    "object_name": ("object name", "name"),
    "target_table": ("target table", "target_table"),
    "grain": ("grain", "target grain"),
    "mapping_sheet": ("mapping sheet",),
    "source_id": ("source id", "source"),
    "file_name": ("file name", "file", "source file"),
    "target_field": ("target field", "field"),
    "source_table": ("source table",),
    "source_field": ("source field",),
    "transformation": ("transformation", "rule text"),
    "rule_id": ("rule id", "rule"),
    "join_filter": ("join / filter condition", "join/filter condition", "join filter condition"),
}
HEADER_SEARCH_ROWS = 10
PER_OBJECT_MAPPING = re.compile(r"^(map[_ ])?[a-z]*\d+[ _]mapping$|^map_[a-z0-9]+$")


def norm(text: Any) -> str:
    s = re.sub(r"[^\w/ ]+", " ", str(text or "")).lower()
    return re.sub(r"\s+", " ", s).strip()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class Finding:
    severity: str  # "error" | "warning" | "info"
    code: str
    message: str
    where: str | None = None


@dataclass
class SourceInfo:
    source_id: str | None
    file_name: str
    declared: bool
    uploaded: bool
    sha256: str | None = None
    rows: int | None = None
    columns: list[str] = field(default_factory=list)


@dataclass
class ObjectInfo:
    object_id: str
    name: str | None
    target_table: str | None
    grain: str | None
    mapping_rows: int = 0
    mapped_sources: list[str] = field(default_factory=list)


@dataclass
class IntakeReport:
    workbook: str
    workbook_sha256: str
    sheets: list[str]
    n_objects: int | str  # int, or "unresolved"
    scope: str  # in_scope | outside_poc_scope | needs_user_confirmation | dev_slice_requires_approval
    objects: list[ObjectInfo]
    sources: list[SourceInfo]
    findings: list[Finding]
    mapping_layout: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "error"]


# ---------------------------------------------------------------------------- sheet reading
def _find_header(rows: list[tuple], required: list[str]) -> tuple[int, list[str], list[str]] | None:
    """Return (row index, canonical names per column, band per column)."""
    for i, row in enumerate(rows[:HEADER_SEARCH_ROWS]):
        cells = [norm(v) for v in row]
        canon = [_canon(c) for c in cells]
        if all(r in canon for r in required):
            bands = [""] * len(cells)
            if i > 0:
                band = ""
                prev = rows[i - 1]
                for j in range(len(cells)):
                    v = norm(prev[j]) if j < len(prev) else ""
                    if v:
                        band = v
                    bands[j] = _band(band)
            return i, canon, bands
    return None


def _canon(cell: str) -> str:
    for key, names in ALIASES.items():
        if cell in names:
            return key
    return cell


def _band(label: str) -> str:
    for b in ("target", "bronze", "source", "trace", "transformation", "join"):
        if b in label:
            return b
    return ""


def _records(ws, required: list[str]) -> tuple[list[dict], list[str], list[str]] | None:
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    found = _find_header(rows, required)
    if not found:
        return None
    i, canon, bands = found
    # qualify duplicates by band (grouped two-row headers)
    names = []
    for c, b in zip(canon, bands):
        names.append(f"{b}.{c}" if b and canon.count(c) > 1 else c)
    recs = []
    for r in rows[i + 1:]:
        if not any(v not in (None, "") for v in r):
            continue
        recs.append({n: (str(v).strip() if v is not None else None) for n, v in zip(names, r) if n})
    return recs, names, bands


def _sheet(wb, candidates: tuple[str, ...]):
    for name in wb.sheetnames:
        if norm(name) in candidates:
            return wb[name]
    return None


# ---------------------------------------------------------------------------- CSV inspection
def inspect_csv(data: bytes) -> tuple[list[str], int, list[Finding]]:
    findings: list[Finding] = []
    text = data.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        return [], 0, [Finding("error", "empty_file", "file is empty")]
    n = 0
    for lineno, row in enumerate(reader, start=2):
        n += 1
        if len(row) != len(header):
            findings.append(Finding("error", "ragged_row", f"row {lineno} has {len(row)} fields, header has {len(header)}"))
    normed = [norm(h) for h in header]
    if any(not h for h in normed):
        findings.append(Finding("error", "empty_header", "a header cell is empty"))
    dups = sorted({h for h in normed if h and normed.count(h) > 1})
    if dups:
        findings.append(Finding("error", "header_collision", f"columns collide after normalization: {', '.join(dups)}"))
    if any(h.startswith("_") for h in header):
        findings.append(Finding("error", "reserved_column", "headers starting with '_' are reserved for audit columns"))
    return header, n, findings


# ---------------------------------------------------------------------------- main entry
def run_intake(workbook_path: Path, source_files: dict[str, bytes]) -> IntakeReport:
    """source_files maps uploaded file name -> bytes."""
    data = workbook_path.read_bytes()
    findings: list[Finding] = []
    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    sheets = list(wb.sheetnames)

    # objects
    objects: list[ObjectInfo] = []
    n: int | str = "unresolved"
    ows = _sheet(wb, OBJECT_SHEETS)
    obj_mapping_sheets: dict[str, str] = {}
    if ows is None:
        findings.append(Finding("warning", "no_object_inventory", "no object inventory sheet; the objects must be confirmed by the user"))
    else:
        got = _records(ows, ["object_id"])
        if not got:
            findings.append(Finding("warning", "object_inventory_unreadable", "object inventory has no recognizable object ID column", ows.title))
        else:
            recs = got[0]
            ids = [r.get("object_id") for r in recs]
            blank = [i for i, v in enumerate(ids) if not v]
            dup = sorted({v for v in ids if v and ids.count(v) > 1})
            if blank:
                findings.append(Finding("warning", "blank_object_id", f"{len(blank)} object inventory row(s) have no object ID", ows.title))
            if dup:
                findings.append(Finding("warning", "duplicate_object_id", f"duplicate object IDs: {', '.join(dup)}", ows.title))
            for r in recs:
                if r.get("object_id"):
                    objects.append(ObjectInfo(r["object_id"], r.get("object_name"), r.get("target_table"), r.get("grain")))
                    if r.get("mapping_sheet"):
                        obj_mapping_sheets[r["mapping_sheet"]] = r["object_id"]
            if not blank and not dup and objects:
                n = len(objects)

    # sources
    sources: list[SourceInfo] = []
    sws = _sheet(wb, SOURCE_SHEETS)
    declared: dict[str, str | None] = {}
    if sws is None:
        findings.append(Finding("warning", "no_source_inventory", "no source inventory sheet"))
    else:
        got = _records(sws, ["file_name"])
        if not got:
            findings.append(Finding("warning", "source_inventory_unreadable", "source inventory has no file name column", sws.title))
        else:
            for r in got[0]:
                if r.get("file_name"):
                    declared[r["file_name"]] = r.get("source_id")
    headers: dict[str, list[str]] = {}
    for fname in sorted(set(declared) | set(source_files)):
        info = SourceInfo(declared.get(fname), fname, fname in declared, fname in source_files)
        if fname in source_files:
            blob = source_files[fname]
            info.sha256 = sha256_bytes(blob)
            cols, nrows, f = inspect_csv(blob)
            info.columns, info.rows = cols, nrows
            headers[Path(fname).stem] = cols
            for x in f:
                x.where = fname
            findings += f
            if fname not in declared:
                findings.append(Finding("warning", "undeclared_upload", f"{fname} was uploaded but is not in the source inventory", fname))
        else:
            findings.append(Finding("error", "declared_source_missing", f"{fname} is declared but was not uploaded", fname))
        sources.append(info)

    # mappings
    layout = None
    map_rows: list[tuple[str, dict]] = []
    for name in sheets:
        ws = wb[name]
        if name.startswith("Map_") or name in obj_mapping_sheets or norm(name) in MAPPING_COMBINED or PER_OBJECT_MAPPING.match(norm(name)):
            got = _records(ws, ["target_field"])
            if not got:
                findings.append(Finding("warning", "mapping_unreadable", "mapping sheet has no target field column", name))
                continue
            recs, cols, bands = got
            layout = "grouped_two_row" if any(bands) else "single_header"
            for r in recs:
                oid = r.get("object_id") or obj_mapping_sheets.get(name)
                if not oid:
                    findings.append(Finding("warning", "unbound_mapping_row", f"mapping row for {r.get('target_field')} has no object ID", name))
                    continue
                map_rows.append((oid, r))
    known = {o.object_id: o for o in objects}
    for oid, r in map_rows:
        o = known.get(oid)
        if o is None:
            findings.append(Finding("warning", "mapping_for_unknown_object", f"mapping rows reference {oid}, which is not in the object inventory"))
            known[oid] = o = ObjectInfo(oid, None, None, None)
        o.mapping_rows += 1
        st = r.get("source_table") or r.get("source.source_table")
        sf = r.get("source_field") or r.get("source.source_field")
        if st and st != "N/A" and st not in o.mapped_sources:
            o.mapped_sources.append(st)
        if st and st != "N/A" and sf and sf != "N/A" and st in headers:
            for col in [c.strip() for c in sf.split(";")]:
                if col not in headers[st]:
                    findings.append(Finding("error", "mapped_column_missing", f"{oid}: {st}.{col} is mapped but not in {st}.csv"))
        cond = r.get("join_filter") or r.get("source.join_filter")
        for t, c in re.findall(r"([a-z_][a-z0-9_]*)\.([a-z_][a-z0-9_]*)", cond or ""):
            if t in headers and c not in headers[t]:
                findings.append(Finding("error", "condition_column_missing", f"{oid}: condition references {t}.{c}, which does not exist"))
    for o in objects:
        if o.mapping_rows == 0:
            findings.append(Finding("warning", "object_without_mappings", f"{o.object_id} has no mapping rows"))

    # literal markers the DOMD author left for a person; intake labels them, it does not interpret them
    for name in sheets:
        for row_no, row in enumerate(wb[name].iter_rows(values_only=True), start=1):
            if any(isinstance(v, str) and "REQUIRES_HUMAN_CLARIFICATION" in v for v in row):
                findings.append(Finding("warning", "clarification_marker", f"row {row_no} is marked REQUIRES_HUMAN_CLARIFICATION", name))

    if n == "unresolved":
        scope = "needs_user_confirmation"
    elif n == 2:
        scope = "in_scope"
    elif n == 1:
        scope = "dev_slice_requires_approval"
    else:
        scope = "outside_poc_scope"
    # de-duplicate findings, keep order
    seen, uniq = set(), []
    for f in findings:
        k = (f.code, f.message, f.where)
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return IntakeReport(workbook_path.name, sha256_bytes(data), sheets, n, scope, objects, sources, uniq, layout)
