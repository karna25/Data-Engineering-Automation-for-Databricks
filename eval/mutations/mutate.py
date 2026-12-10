"""Create deliberately mutated copies of an expected outcome, to prove the evaluator detects them (T16).

Usage: python eval/mutations/mutate.py <expected.csv> <out_dir>
Writes: drop_row.csv, duplicate_row.csv, changed_value.csv, decimal_drift.csv, missing_column.csv
"""
from __future__ import annotations

import csv
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

MUTATIONS = ["drop_row", "duplicate_row", "changed_value", "decimal_drift", "missing_column"]


def mutate(src: Path, out_dir: Path) -> dict[str, Path]:
    with src.open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        cols, rows = list(r.fieldnames or []), list(r)
    out_dir.mkdir(parents=True, exist_ok=True)
    made = {}

    def save(name: str, c: list[str], rs: list[dict]) -> None:
        p = out_dir / f"{name}.csv"
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=c, extrasaction="ignore", lineterminator="\n")
            w.writeheader()
            w.writerows(rs)
        made[name] = p

    save("drop_row", cols, rows[1:])
    save("duplicate_row", cols, rows + [dict(rows[0])])
    changed = [dict(x) for x in rows]
    changed[2][cols[1]] = (changed[2][cols[1]] or "") + "X"
    save("changed_value", cols, changed)
    drift = [dict(x) for x in rows]
    for c in cols:
        try:
            drift[3][c] = str(Decimal(drift[3][c]) + Decimal("0.01")) if "." in drift[3][c] else drift[3][c]
        except InvalidOperation:
            continue
    if drift[3] == rows[3]:
        last = cols[-2]
        drift[3][last] = (drift[3][last] or "") + "1"
    save("decimal_drift", cols, drift)
    save("missing_column", cols[:-1], rows)
    return made


if __name__ == "__main__":
    for name, path in mutate(Path(sys.argv[1]), Path(sys.argv[2])).items():
        print(name, path)
