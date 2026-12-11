"""Runtime settings. Read from the process environment only (the root .env is loaded into it at startup by
envfile.bootstrap); this module never writes .env."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path


def _env(name: str, default: str) -> str:
    """A setting from the environment. Empty values and template placeholders (`<...>`) count as unset."""
    v = os.environ.get(name)
    if v is None or v.strip() == "" or ("<" in v and ">" in v):
        return default
    return v.strip()


DEFAULT_WORKSPACE_ROOT = "/Workspace/Shared/databricks_automation/runs"
# The sample root shipped in early versions. It is not a real folder, so it is treated as unset.
LEGACY_WORKSPACE_ROOTS = {"/Workspace/approved_root/runs", "/Workspace/approved_root/runs/"}


def _workspace_root() -> str:
    v = _env("DBX_WORKSPACE_ROOT", DEFAULT_WORKSPACE_ROOT)
    return DEFAULT_WORKSPACE_ROOT if v in LEGACY_WORKSPACE_ROOTS else v.rstrip("/")


def _model_id() -> str:
    # DBXAUTO_MODEL_ID is the documented name (.env.example). DBXAUTO_MODEL is accepted for older local setups.
    return _env("DBXAUTO_MODEL_ID", _env("DBXAUTO_MODEL", "claude-opus-5-5"))


@dataclass(frozen=True)
class Caps:
    """Proposed per-run limits (configurable; shown to the user before approval)."""
    model_budget_usd: Decimal = Decimal("10.00")
    max_output_tokens_per_request: int = 32000
    max_notebook_jobs: int = 14
    max_ingestion_attempts: int = 2
    job_timeout_minutes: int = 20
    run_elapsed_minutes: int = 90
    repair_rounds_per_notebook: int = 2


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("DBXAUTO_DATA_DIR", "local_runs")))
    catalog: str = field(default_factory=lambda: _env("DBX_CATALOG", "poc_dev"))
    workspace_root: str = field(default_factory=_workspace_root)
    host: str = field(default_factory=lambda: _env("DBX_HOST", _env("DATABRICKS_HOST", "")))
    orchestrator_id: str = field(default_factory=lambda: _env("DBX_ORCHESTRATOR_CLIENT_ID", "orchestrator-sp"))
    development_id: str = field(default_factory=lambda: _env("DBX_DEVELOPMENT_APP_ID", "development-sp"))
    qa_id: str = field(default_factory=lambda: _env("DBX_QA_APP_ID", "qa-sp"))
    live_enabled: bool = field(default_factory=lambda: _env("DBX_LIVE_ENABLED", "false").lower() == "true")
    # SQL warehouse the orchestrator uses for provisioning DDL and Bronze loads in live mode (needs CAN USE).
    warehouse_id: str = field(default_factory=lambda: _env("DBX_WAREHOUSE_ID", ""))
    compute_profile: str = field(default_factory=lambda: _env("DBX_COMPUTE_PROFILE", "serverless_jobs"))
    caps: Caps = field(default_factory=Caps)
    # Phase 4: the agent workflow (planning, notebook generation, jobs) is not connected. The step-wise
    # harness endpoints answer NOT_IMPLEMENTED_AGENT_PHASE until this is enabled in a later phase.
    agent_phase_enabled: bool = field(default_factory=lambda: _env("DBXAUTO_AGENT_PHASE", "false").lower() == "true")
    # Labelled test events (clarification, scope change) for exercising the UI before Claude is connected.
    # Only ever honoured with the fake workspace.
    test_events_enabled: bool = field(default_factory=lambda: _env("DBXAUTO_TEST_EVENTS", "true").lower() == "true")
    approval_ttl_hours: float = field(default_factory=lambda: float(_env("DBXAUTO_APPROVAL_TTL_HOURS", "24")))
    # Claude (Phase 6). Paid calls stay off unless the person enables them in the process environment;
    # credentials are read by the Anthropic SDK from the environment or a sign-in profile, never from here.
    model_id: str = field(default_factory=_model_id)
    model_effort: str = field(default_factory=lambda: _env("DBXAUTO_MODEL_EFFORT", "medium"))
    paid_calls_enabled: bool = field(default_factory=lambda: _env("DBXAUTO_PAID_CALLS", "false").lower() == "true")
    max_turns_per_node: int = 20  # live run r20261211wgog needed all 12 turns for one Development notebook
    min_output_tokens: int = 4000
    max_upload_bytes_per_file: int = 25 * 1024 * 1024
    max_upload_bytes_total: int = 100 * 1024 * 1024
    max_upload_files: int = 40
    max_runs_per_minute: int = 20
    event_retention_per_run: int = 5000

    @property
    def ledger_path(self) -> Path:
        return self.data_dir / "ledger.sqlite"

    @property
    def artifact_dir(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def upload_dir(self) -> Path:
        return self.data_dir / "uploads"


# Estimated prices in USD per million tokens. Source: Anthropic model reference (cached 2026-11-03), to be
# re-checked against the pricing page before paid use. The Anthropic bill is the authority; these are estimates.
PRICE_TABLE_VERSION = "2026-11-03"
PRICES: dict[str, dict[str, Decimal]] = {
    "claude-opus-5-5": {"input": Decimal("4.00"), "output": Decimal("20.00"), "cache_read": Decimal("0.20"), "cache_write": Decimal("5.00")},
    "claude-sonnet-5-5": {"input": Decimal("2.00"), "output": Decimal("10.00"), "cache_read": Decimal("0.10"), "cache_write": Decimal("2.50")},
    "claude-haiku-5-5": {"input": Decimal("0.10"), "output": Decimal("0.50"), "cache_read": Decimal("0.01"), "cache_write": Decimal("0.125")},
}
# Cache-write prices are UNVERIFIED and estimated as 1.25 x input (5-minute cache); Haiku cache read is UNVERIFIED.
