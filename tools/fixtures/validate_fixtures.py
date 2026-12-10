"""Self-consistency checks for _FIXTURES/ (no expected results involved).

Usage: python tools/fixtures/validate_fixtures.py [repo_root]
Prints findings per fixture. The flagship and alternate fixtures must have none;
problem variants must show their deliberate defect.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from openpyxl import load_workbook

OBJ_SHEETS = ("Objects", "Object List")
SRC_SHEETS = ("Sources", "Source List")


def _rows(ws, header_hint: str) -> list[dict]:
    rows = list(ws.iter_rows(values_only=True))
    for i, r in enumerate(rows):
        if r and any(isinstance(v, str) and v.strip().lower() == header_hint for v in r):
            hdr = [str(v).strip().lower() if v is not None else "" for v in r]
            return [dict(zip(hdr, rr)) for rr in rows[i + 1:] if any(v is not None for v in rr)]
    return []


def headers(path: Path) -> list[str]:
    with path.open(newline="", encoding="utf-8") as f:
        return next(csv.reader(f))


def validate(fx: Path) -> list[str]:
    findings: list[str] = []
    wb = load_workbook(fx / "domd.xlsx", read_only=True, data_only=True)
    names = wb.sheetnames
    obj_sheet = next((s for s in OBJ_SHEETS if s in names), None)
    src_sheet = next((s for s in SRC_SHEETS if s in names), None)
    objects = []
    if not obj_sheet:
        findings.append("no object inventory: N unresolved")
    else:
        hint = "object id" if obj_sheet == "Objects" else "obj_id"
        objects = [r[hint] for r in _rows(wb[obj_sheet], hint) if r.get(hint)]
        if len(objects) != 2:
            findings.append(f"object count {len(objects)}: outside two-object scope")
    if not src_sheet:
        findings.append("no source inventory")
        return findings
    hint, fcol = ("source id", "file name") if src_sheet == "Sources" else ("source", "file")
    srcs = _rows(wb[src_sheet], hint)
    table_cols: dict[str, set[str]] = {}
    for s in srcs:
        p = fx / s[fcol]
        if not p.exists():
            findings.append(f"declared source missing: {s[fcol]}")
            continue
        table_cols[p.stem] = set(headers(p))
    for p in fx.glob("*.csv"):
        if p.name not in {s[fcol] for s in srcs}:
            findings.append(f"undeclared upload: {p.name}")
    # mapping columns must exist in their source files
    map_rows = []
    for s in names:
        if s.startswith("Map_"):
            map_rows += [(r.get("source table"), r.get("source field"), r.get("rule id"), r.get("join / filter condition")) for r in _rows(wb[s], "target field")]
        if s == "Mappings":
            map_rows += [(r.get("source table"), r.get("source field"), r.get("rule"), None) for r in _rows(wb[s], "target field")]
    for table, field, _, cond in map_rows:
        if not table or table == "N/A" or not field or field == "N/A":
            continue
        for f in str(field).split(";"):
            if table in table_cols and f.strip() not in table_cols[table]:
                findings.append(f"mapped column missing: {table}.{f.strip()}")
        if cond:
            for token in str(cond).replace("(", " ").replace(")", " ").split():
                if "." in token and token.split(".")[0] in table_cols:
                    t, c = token.split(".", 1)
                    if c.strip("',") not in table_cols[t]:
                        findings.append(f"condition references missing column: {t}.{c}")
    rules_sheet = "Rules" if "Rules" in names else ("Business Rules" if "Business Rules" in names else None)
    if rules_sheet:
        hint = "rule id" if rules_sheet == "Rules" else "rule"
        rule_ids = {r[hint] for r in _rows(wb[rules_sheet], hint)}
        for _, _, rid, _ in map_rows:
            if rid and rid not in rule_ids:
                findings.append(f"mapping cites unknown rule {rid}")
    if "Joins" in names:
        for j in _rows(wb["Joins"], "condition"):
            for token in str(j["condition"]).replace("(", " ").replace(")", " ").split():
                if "." in token and token.split(".")[0] in table_cols and token.split(".", 1)[1] not in table_cols[token.split(".")[0]]:
                    findings.append(f"join references missing column: {token}")
    return sorted(set(findings))


def main(root: Path) -> int:
    fx_root = root / "_FIXTURES"
    bad = 0
    for fx in [fx_root / "flagship", fx_root / "alternate", *sorted((fx_root / "variants").iterdir())]:
        f = validate(fx)
        print(f"{fx.relative_to(root)}: {'OK' if not f else ''}")
        for x in f:
            print("   -", x)
        if fx.parent.name != "variants" and f:
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2]))
