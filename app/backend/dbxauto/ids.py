"""Identifiers: run IDs and safe Unity Catalog names."""
from __future__ import annotations

import datetime as dt
import re
import secrets
import string

RUN_ID_RE = re.compile(r"^r[0-9]{8}[a-z0-9]{4}$")
IDENT_RE = re.compile(r"^[a-z0-9_]+$")
_ALPHABET = string.ascii_lowercase + string.digits


def new_run_id(today: dt.date | None = None) -> str:
    today = today or dt.datetime.now(dt.timezone.utc).date()
    return f"r{today:%Y%m%d}" + "".join(secrets.choice(_ALPHABET) for _ in range(4))


def check_run_id(run_id: str) -> str:
    if not RUN_ID_RE.match(run_id):
        raise ValueError(f"invalid run id: {run_id!r}")
    return run_id


def check_ident(name: str) -> str:
    if not IDENT_RE.match(name):
        raise ValueError(f"unsafe identifier: {name!r}")
    return name


def run_schemas(catalog: str, run_id: str) -> dict[str, str]:
    check_ident(catalog)
    check_run_id(run_id)
    return {
        "bronze": f"{catalog}.run_{run_id}_bronze",
        "curated": f"{catalog}.run_{run_id}_curated",
        "evidence": f"{catalog}.run_{run_id}_evidence",
        "staging_volume": f"{catalog}.run_{run_id}_bronze.staging",
        "evidence_volume": f"{catalog}.run_{run_id}_evidence.qa_evidence",
    }
