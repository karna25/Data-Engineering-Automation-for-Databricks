"""Deterministic Bronze ingestion: raw strings plus audit columns. Re-ingestion within a run replaces tables."""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from .config import Settings
from .databricks.client import DatabricksClient, PermissionDenied
from .ids import run_schemas
from .intake import inspect_csv, sha256_bytes
from .ledger import Ledger, now
from .provisioning import volume_path

AUDIT_COLUMNS = ["_ingest_run_id", "_ingested_at", "_source_file", "_file_sha256", "_source_row_number"]
SAFE_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\.csv$")


class IngestionCapReached(Exception):
    pass


@dataclass
class TableResult:
    file_name: str
    table: str
    rows: int
    sha256: str
    columns: dict[str, str]  # original header -> Bronze column


@dataclass
class IngestionResult:
    attempt: int
    status: str  # succeeded | failed
    tables: list[TableResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def bronze_column(header: str) -> str:
    c = re.sub(r"[^0-9a-zA-Z_]+", "_", header.strip()).strip("_").lower()
    return c or "column"


def ingest(settings: Settings, client: DatabricksClient, ledger: Ledger, run_id: str, files: dict[str, bytes]) -> IngestionResult:
    attempts = ledger.one("SELECT COUNT(*) AS n FROM ingestions WHERE run_id = ?", (run_id,))["n"]
    if attempts >= settings.caps.max_ingestion_attempts:
        raise IngestionCapReached(f"ingestion cap of {settings.caps.max_ingestion_attempts} attempts reached")
    attempt = attempts + 1
    res = IngestionResult(attempt, "succeeded")
    schemas = run_schemas(settings.catalog, run_id)
    me = settings.orchestrator_id
    for name, data in sorted(files.items()):
        try:
            if not SAFE_FILE.match(name) or PurePosixPath(name).name != name:
                raise ValueError(f"unsafe file name {name!r}")
            header, _, problems = inspect_csv(data)
            errs = [p.message for p in problems if p.severity == "error"]
            if errs:
                raise ValueError("; ".join(errs))
            digest = sha256_bytes(data)
            client.put_file(volume_path(schemas["staging_volume"], name), data, as_principal=me)
            cols = {h: bronze_column(h) for h in header}
            reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
            next(reader)
            ts = now()
            rows = []
            for i, rec in enumerate(reader, start=1):
                row = {cols[h]: v for h, v in zip(header, rec)}
                row.update({"_ingest_run_id": run_id, "_ingested_at": ts, "_source_file": name,
                            "_file_sha256": digest, "_source_row_number": i})
                rows.append(row)
            table = f"{schemas['bronze']}.{bronze_column(PurePosixPath(name).stem)}"
            client.write_table(table, rows, as_principal=me, mode="overwrite")
            if len(client.read_table(table, as_principal=me)) != len(rows):
                raise RuntimeError(f"row count mismatch after writing {table}")
            res.tables.append(TableResult(name, table, len(rows), digest, cols))
        except PermissionDenied as e:
            res.status = "failed"
            res.errors.append(f"{name}: permission denied: {e}")
        except Exception as e:  # noqa: BLE001
            res.status = "failed"
            res.errors.append(f"{name}: {e}")
    ledger.execute("INSERT INTO ingestions (run_id, attempt, at, status, detail_json) VALUES (?,?,?,?,?)",
                   (run_id, attempt, now(), res.status,
                    json.dumps({"tables": [vars(t) for t in res.tables], "errors": res.errors})))
    if attempt > 1:
        # Decision D-13: objects built from replaced Bronze are stale until rebuilt.
        ledger.execute("UPDATE objects SET stale = 1 WHERE run_id = ? AND state NOT IN ('pending','contract_ready','awaiting_clarification')", (run_id,))
    ledger.event(run_id, "ingestion", payload={"attempt": attempt, "status": res.status, "tables": len(res.tables), "errors": res.errors},
                 synthetic=getattr(client, "synthetic", False))
    return res
