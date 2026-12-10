"""Per-run schema, volume and grant provisioning as the orchestrator principal (idempotent)."""
from __future__ import annotations

from .config import Settings
from .databricks.client import DatabricksClient
from .ids import check_ident, run_schemas
from .ledger import Ledger


def provisioning_statements(settings: Settings, run_id: str) -> list[str]:
    s = run_schemas(settings.catalog, run_id)
    dev, qa = settings.development_id, settings.qa_id
    for ident in (dev, qa):
        if "`" in ident:
            raise ValueError("principal ids may not contain backticks")
    return [
        f"CREATE SCHEMA IF NOT EXISTS {s['bronze']}",
        f"CREATE SCHEMA IF NOT EXISTS {s['curated']}",
        f"CREATE SCHEMA IF NOT EXISTS {s['evidence']}",
        f"CREATE VOLUME IF NOT EXISTS {s['staging_volume']}",
        f"CREATE VOLUME IF NOT EXISTS {s['evidence_volume']}",
        f"GRANT USE SCHEMA, SELECT ON SCHEMA {s['bronze']} TO `{dev}`",
        f"GRANT USE SCHEMA, CREATE TABLE, MODIFY, SELECT ON SCHEMA {s['curated']} TO `{dev}`",
        f"GRANT USE SCHEMA, SELECT ON SCHEMA {s['bronze']} TO `{qa}`",
        f"GRANT USE SCHEMA, SELECT ON SCHEMA {s['curated']} TO `{qa}`",
        f"GRANT USE SCHEMA ON SCHEMA {s['evidence']} TO `{qa}`",
        f"GRANT READ VOLUME, WRITE VOLUME ON VOLUME {s['evidence_volume']} TO `{qa}`",
    ]


def volume_path(volume: str, *parts: str) -> str:
    cat, sch, vol = volume.split(".")
    for p in parts:
        if not p or "/" in p or p in {".", ".."}:
            raise ValueError(f"unsafe path part {p!r}")
    return "/".join(["/Volumes", cat, sch, vol, *parts])


def provision_run(settings: Settings, client: DatabricksClient, ledger: Ledger, run_id: str) -> dict:
    check_ident(settings.catalog)
    statements = provisioning_statements(settings, run_id)
    for st in statements:
        client.execute_sql(st, as_principal=settings.orchestrator_id)
    ledger.event(run_id, "provisioned", payload={"statements": len(statements), **run_schemas(settings.catalog, run_id)},
                 synthetic=getattr(client, "synthetic", False))
    return run_schemas(settings.catalog, run_id)
