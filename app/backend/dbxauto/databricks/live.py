"""Live Databricks adapter (Databricks SDK, OAuth M2M as the orchestrator principal).

Construction requires DBX_LIVE_ENABLED=true and complete settings; otherwise it raises LiveDisabled. Constructing it
makes no billable call. What it then does is decided by the run graph, which only acts on a run whose approval carries
an explicit live authorization (see RunManager.require_live_authorization):

  execute_sql / write_table / read_table   SQL statements on the configured SQL warehouse (DBX_WAREHOUSE_ID)
  put_file / read_file                     Unity Catalog volume files (Files API)
  import_notebook / notebook_source        workspace import and export; the run-as principal gets CAN_RUN on its notebook
  submit_run / get_run / cancel_run        one-time job runs on serverless compute, run as Development or QA

The backend authenticates only as the orchestrator. Development and QA are only ever named as a job's run-as identity.
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
import time
from pathlib import PurePosixPath

from ..ids import check_ident
from .client import LiveDisabled, PermissionDenied, RunInfo

_COL = re.compile(r"^[a-z0-9_]+$")
_BATCH_ROWS = 100
_RUN_NAME = "dbxauto {key}"


def run_name_for(key: str) -> str:
    return _RUN_NAME.format(key=key)


def idempotency_token(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:64]


def _qualified(table: str) -> str:
    parts = table.replace("`", "").split(".")
    if len(parts) != 3:
        raise ValueError(f"expected catalog.schema.table, got {table!r}")
    for p in parts:
        check_ident(p)
    return ".".join(parts)


class LiveDatabricks:
    synthetic = False

    def __init__(self, settings, workspace_client=None) -> None:
        self.settings = settings
        if not settings.live_enabled:
            raise LiveDisabled("live Databricks access is disabled (DBX_LIVE_ENABLED is not true)")
        missing = [k for k, v in (("DBX_HOST", settings.host), ("DBX_WAREHOUSE_ID", settings.warehouse_id),
                                  ("DBX_ORCHESTRATOR_CLIENT_ID", settings.orchestrator_id)) if not v or v == "orchestrator-sp"]
        if missing:
            raise LiveDisabled("live Databricks access needs " + ", ".join(missing) + " in .env (run START_POC.cmd --preflight)")
        if settings.compute_profile != "serverless_jobs":
            raise LiveDisabled(f"compute profile {settings.compute_profile} is not supported; use serverless_jobs")
        self.w = workspace_client if workspace_client is not None else self._client(settings)
        self.run_as_for = {"development": settings.development_id, "qa": settings.qa_id}

    @staticmethod
    def _client(settings):
        import os

        from databricks.sdk import WorkspaceClient

        secret = os.environ.get("DBX_ORCHESTRATOR_CLIENT_SECRET") or os.environ.get("DATABRICKS_CLIENT_SECRET")
        if not secret or ("<" in secret and ">" in secret):
            raise LiveDisabled("DBX_ORCHESTRATOR_CLIENT_SECRET is not set in .env (START_POC.cmd --setup-secrets)")
        return WorkspaceClient(host=settings.host, client_id=settings.orchestrator_id, client_secret=secret,
                               auth_type="oauth-m2m", product="databricks-automation", product_version="1")

    # ------------------------------------------------------------------ error mapping
    @staticmethod
    def _wrap(exc: Exception):
        name = type(exc).__name__
        if name in {"PermissionDenied", "Unauthenticated"} or "PERMISSION_DENIED" in str(exc):
            return PermissionDenied(str(exc)[:500])
        if name in {"NotFound", "ResourceDoesNotExist"}:
            return FileNotFoundError(str(exc)[:500])
        return exc

    def _call(self, fn, *a, **k):
        try:
            return fn(*a, **k)
        except (PermissionDenied, FileNotFoundError, ValueError):
            raise
        except Exception as e:  # noqa: BLE001
            raise self._wrap(e) from e

    # ------------------------------------------------------------------ SQL on the warehouse
    def _statement(self, statement: str, parameters=None):
        from databricks.sdk.service.sql import Disposition, ExecuteStatementRequestOnWaitTimeout, Format, StatementState

        resp = self._call(self.w.statement_execution.execute_statement, statement, self.settings.warehouse_id,
                          wait_timeout="50s", on_wait_timeout=ExecuteStatementRequestOnWaitTimeout.CONTINUE, parameters=parameters,
                          disposition=Disposition.INLINE, format=Format.JSON_ARRAY)
        deadline = time.time() + self.settings.caps.job_timeout_minutes * 60
        while resp.status and resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
            if time.time() > deadline:
                self._call(self.w.statement_execution.cancel_execution, resp.statement_id)
                raise RuntimeError("SQL statement timed out on the warehouse")
            time.sleep(2)
            resp = self._call(self.w.statement_execution.get_statement, resp.statement_id)
        state = resp.status.state if resp.status else None
        if state != StatementState.SUCCEEDED:
            msg = (resp.status.error.message if resp.status and resp.status.error else "") or str(state)
            if "PERMISSION_DENIED" in msg.upper() or "INSUFFICIENT_PERMISSIONS" in msg.upper() or "does not have" in msg:
                raise PermissionDenied(msg[:500])
            raise RuntimeError(f"SQL statement failed: {msg[:500]}")
        return resp

    def execute_sql(self, statement: str, *, as_principal: str) -> None:
        self._require_orchestrator(as_principal)
        self._statement(statement)

    def write_table(self, table: str, rows: list[dict], *, as_principal: str, mode: str = "overwrite") -> None:
        from databricks.sdk.service.sql import StatementParameterListItem

        self._require_orchestrator(as_principal)
        name = _qualified(table)
        if not rows:
            raise ValueError(f"no rows to write to {name}")
        cols = list(rows[0].keys())
        for c in cols:
            if not _COL.match(c):
                raise ValueError(f"unsafe column name {c!r}")
        types = {c: ("BIGINT" if c == "_source_row_number" else "STRING") for c in cols}
        if mode == "overwrite":
            self._statement(f"CREATE OR REPLACE TABLE {name} (" + ", ".join(f"{c} {types[c]}" for c in cols) + ")")
        for start in range(0, len(rows), _BATCH_ROWS):
            batch, params, values = rows[start:start + _BATCH_ROWS], [], []
            for i, row in enumerate(batch):
                marks = []
                for j, c in enumerate(cols):
                    p = f"p{i}_{j}"
                    v = row.get(c)
                    params.append(StatementParameterListItem(name=p, value=None if v is None else str(v), type=types[c]))
                    marks.append(f":{p}")
                values.append("(" + ", ".join(marks) + ")")
            self._statement(f"INSERT INTO {name} ({', '.join(cols)}) VALUES " + ", ".join(values), params)

    def read_table(self, table: str, *, as_principal: str) -> list[dict]:
        self._require_orchestrator(as_principal)
        resp = self._statement(f"SELECT * FROM {_qualified(table)}")
        cols = [c.name for c in (resp.manifest.schema.columns or [])] if resp.manifest and resp.manifest.schema else []
        out, result = [], resp.result
        while result is not None:
            out.extend(dict(zip(cols, r)) for r in (result.data_array or []))
            nxt = result.next_chunk_index
            result = self._call(self.w.statement_execution.get_statement_result_chunk_n, resp.statement_id, nxt) if nxt else None
        return out

    def table_exists(self, table: str) -> bool:
        return bool(self._call(self.w.tables.exists, _qualified(table)).table_exists)

    # ------------------------------------------------------------------ volume files
    def put_file(self, path: str, data: bytes, *, as_principal: str) -> None:
        self._require_orchestrator(as_principal)
        self._volume_path(path)
        self._call(self.w.files.upload, path, io.BytesIO(data), overwrite=True)

    def read_file(self, path: str, *, as_principal: str) -> bytes:
        self._require_orchestrator(as_principal)
        self._volume_path(path)
        resp = self._call(self.w.files.download, path)
        return resp.contents.read()

    def _volume_path(self, path: str) -> None:
        m = re.match(r"^/Volumes/([a-z0-9_]+)/([a-z0-9_]+)/([a-z0-9_]+)/[^/]", path)
        if not m or m.group(1) != self.settings.catalog or ".." in path.split("/"):
            raise ValueError(f"not a volume path in catalog {self.settings.catalog}: {path}")

    # ------------------------------------------------------------------ notebooks
    def _in_root(self, path: str) -> None:
        root = self.settings.workspace_root.rstrip("/") + "/"
        if not path.startswith(root) or ".." in path.split("/"):
            raise ValueError(f"notebook path {path} is outside the approved workspace root {root}")

    def import_notebook(self, path: str, source: str, *, as_principal: str) -> None:
        from databricks.sdk.service.workspace import (ImportFormat, Language, WorkspaceObjectAccessControlRequest,
                                                      WorkspaceObjectPermissionLevel)

        self._require_orchestrator(as_principal)
        self._in_root(path)
        kind = PurePosixPath(path).name.split("_", 1)[0]
        run_as = self.run_as_for.get(kind)
        if run_as is None:
            raise ValueError(f"cannot tell the run-as principal for {path}")
        self._call(self.w.workspace.mkdirs, str(PurePosixPath(path).parent))
        self._call(self.w.workspace.import_, path, content=base64.b64encode(source.encode("utf-8")).decode("ascii"),
                   format=ImportFormat.SOURCE, language=Language.PYTHON, overwrite=True)
        # The job's run-as principal may run this notebook, and only this one (QA never gets Development's code).
        info = self._call(self.w.workspace.get_status, path)
        self._call(self.w.workspace.update_permissions, "notebooks", str(info.object_id), access_control_list=[
            WorkspaceObjectAccessControlRequest(service_principal_name=run_as, permission_level=WorkspaceObjectPermissionLevel.CAN_RUN)])

    def notebook_source(self, path: str) -> str:
        from databricks.sdk.service.workspace import ExportFormat

        self._in_root(path)
        resp = self._call(self.w.workspace.export, path, format=ExportFormat.SOURCE)
        return base64.b64decode(resp.content or "").decode("utf-8")

    # ------------------------------------------------------------------ jobs
    def submit_run(self, *, notebook_path: str, params: dict[str, str], run_as: str, idempotency_key: str,
                   timeout_seconds: int, as_principal: str) -> str:
        from databricks.sdk.service.jobs import JobRunAs, NotebookTask, Source, SubmitTask

        self._require_orchestrator(as_principal)
        self._in_root(notebook_path)
        if run_as not in self.run_as_for.values() or run_as == self.settings.orchestrator_id:
            raise PermissionDenied(f"{run_as} is not an approved run-as identity")
        wait = self._call(self.w.jobs.submit, run_name=run_name_for(idempotency_key), idempotency_token=idempotency_token(idempotency_key),
                          timeout_seconds=timeout_seconds, run_as=JobRunAs(service_principal_name=run_as),
                          tasks=[SubmitTask(task_key="notebook", timeout_seconds=timeout_seconds,
                                            notebook_task=NotebookTask(notebook_path=notebook_path, base_parameters=dict(params),
                                                                       source=Source.WORKSPACE))])
        return str(wait.response.run_id)

    _ACTIVE = {"PENDING": "PENDING", "QUEUED": "PENDING", "BLOCKED": "PENDING", "WAITING_FOR_RETRY": "PENDING",
               "RUNNING": "RUNNING", "TERMINATING": "RUNNING"}

    def get_run(self, run_id: str, *, as_principal: str) -> RunInfo:
        try:
            run = self._call(self.w.jobs.get_run, int(run_id))
        except FileNotFoundError as e:
            raise KeyError(run_id) from e
        st = run.state
        life = str(getattr(st.life_cycle_state, "value", st.life_cycle_state) or "")
        if life in self._ACTIVE:
            return RunInfo(run_id, self._ACTIVE[life])
        result = str(getattr(st.result_state, "value", st.result_state) or "")
        exit_value, error = None, None
        task_run = (run.tasks or [None])[0]
        if task_run is not None and task_run.run_id:
            try:
                out = self._call(self.w.jobs.get_run_output, task_run.run_id)
                if out.notebook_output and out.notebook_output.result is not None:
                    exit_value = out.notebook_output.result
                if out.error:
                    error = (out.error + ("\n" + out.error_trace if out.error_trace else ""))[:4000]
            except Exception as e:  # noqa: BLE001 - the state is still reported
                error = f"run output unavailable: {str(e)[:300]}"
        if life != "TERMINATED":  # INTERNAL_ERROR, SKIPPED
            return RunInfo(run_id, "TERMINATED", "FAILED", exit_value, f"INTERNAL_ERROR {life}: {st.state_message or ''} {error or ''}"[:4000])
        if result not in {"SUCCESS", "FAILED", "TIMEDOUT", "CANCELED"}:
            error = f"{result}: {st.state_message or ''} {error or ''}"[:4000]
            result = "FAILED"
        return RunInfo(run_id, "TERMINATED", result, exit_value, error or (st.state_message if result != "SUCCESS" else None))

    def cancel_run(self, run_id: str, *, as_principal: str) -> None:
        self._require_orchestrator(as_principal)
        self._call(self.w.jobs.cancel_run, int(run_id))

    def find_run_by_key(self, idempotency_key: str, *, as_principal: str) -> RunInfo | None:
        from databricks.sdk.service.jobs import RunType

        want = run_name_for(idempotency_key)
        for i, r in enumerate(self._call(self.w.jobs.list_runs, run_type=RunType.SUBMIT_RUN, limit=25)):
            if r.run_name == want:
                return self.get_run(str(r.run_id), as_principal=as_principal)
            if i >= 200:
                break
        return None

    # ------------------------------------------------------------------ guard
    def _require_orchestrator(self, principal: str) -> None:
        if principal != self.settings.orchestrator_id:
            raise PermissionDenied("the backend acts only as the orchestrator principal")
