"""Live Databricks adapter (Databricks SDK, OAuth M2M as the orchestrator principal).

Deliberately inert: every call raises LiveDisabled unless DBX_LIVE_ENABLED=true, and live use also
requires the user's explicit authorization for the limited live-check milestone. The SDK calls are
filled in at that milestone, after the permission-readiness checklist is reviewed.
"""
from __future__ import annotations

from .client import LiveDisabled, RunInfo


class LiveDatabricks:
    def __init__(self, settings) -> None:
        self.settings = settings
        if not settings.live_enabled:
            raise LiveDisabled("live Databricks access is disabled (DBX_LIVE_ENABLED is not true)")
        raise LiveDisabled("live adapter is not enabled before the authorized live-check milestone")

    def get_run(self, run_id: str, *, as_principal: str) -> RunInfo:  # pragma: no cover
        raise LiveDisabled("not available")
