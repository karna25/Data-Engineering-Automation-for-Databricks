"""Runtime settings. Read from the process environment only; this module never writes .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Caps:
    """Proposed per-run limits (configurable; shown to the user before approval)."""
    model_budget_usd: Decimal = Decimal("5.00")
    max_output_tokens_per_request: int = 15000
    max_notebook_jobs: int = 14
    max_ingestion_attempts: int = 2
    job_timeout_minutes: int = 20
    run_elapsed_minutes: int = 90
    repair_rounds_per_notebook: int = 2


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DBXAUTO_DATA_DIR", "local_runs")))
    catalog: str = field(default_factory=lambda: _env("DBX_CATALOG", "poc_dev"))
    workspace_root: str = field(default_factory=lambda: _env("DBX_WORKSPACE_ROOT", "/Workspace/approved_root/runs"))
    orchestrator_id: str = field(default_factory=lambda: _env("DBX_ORCHESTRATOR_CLIENT_ID", "orchestrator-sp"))
    development_id: str = field(default_factory=lambda: _env("DBX_DEVELOPMENT_APP_ID", "development-sp"))
    qa_id: str = field(default_factory=lambda: _env("DBX_QA_APP_ID", "qa-sp"))
    live_enabled: bool = field(default_factory=lambda: _env("DBX_LIVE_ENABLED", "false").lower() == "true")
    caps: Caps = field(default_factory=Caps)

    @property
    def ledger_path(self) -> Path:
        return self.data_dir / "ledger.sqlite"

    @property
    def artifact_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"
