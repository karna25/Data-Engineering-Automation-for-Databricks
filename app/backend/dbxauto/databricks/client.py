"""The interface every Databricks backend (fake or live) implements. All calls are made as a named principal."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class PermissionDenied(Exception):
    """Raised when the acting principal lacks a privilege (maps to the infrastructure/permission failure class)."""


class LiveDisabled(RuntimeError):
    """Raised when live Databricks access is attempted without explicit enablement."""


@dataclass
class RunInfo:
    run_id: str
    state: str  # PENDING | RUNNING | TERMINATED | INTERNAL_ERROR
    result_state: str | None = None  # SUCCESS | FAILED | TIMEDOUT | CANCELED
    exit_value: str | None = None
    error: str | None = None
    run_as: str | None = None
    idempotency_key: str | None = None
    params: dict[str, str] = field(default_factory=dict)


class DatabricksClient(Protocol):
    def execute_sql(self, statement: str, *, as_principal: str) -> None: ...
    def write_table(self, table: str, rows: list[dict], *, as_principal: str, mode: str = "overwrite") -> None: ...
    def read_table(self, table: str, *, as_principal: str) -> list[dict]: ...
    def table_exists(self, table: str) -> bool: ...
    def put_file(self, path: str, data: bytes, *, as_principal: str) -> None: ...
    def read_file(self, path: str, *, as_principal: str) -> bytes: ...
    def import_notebook(self, path: str, source: str, *, as_principal: str) -> None: ...
    def notebook_source(self, path: str) -> str: ...
    def submit_run(self, *, notebook_path: str, params: dict[str, str], run_as: str, idempotency_key: str,
                   timeout_seconds: int, as_principal: str) -> str: ...
    def get_run(self, run_id: str, *, as_principal: str) -> RunInfo: ...
    def cancel_run(self, run_id: str, *, as_principal: str) -> None: ...
    def find_run_by_key(self, idempotency_key: str, *, as_principal: str) -> RunInfo | None: ...
