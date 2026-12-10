"""In-memory Databricks stand-in for offline development and tests.

It enforces Unity Catalog-style ownership and grants so permission behavior can be tested without
a workspace. Notebook execution is delegated to an "executor" callable supplied by the caller,
which receives a context that reads and writes as the job's run-as principal.
Everything produced by this fake is labelled synthetic; it is never evidence of live execution.
"""
from __future__ import annotations

import itertools
import re
import threading
from dataclasses import dataclass, field
from typing import Callable

from .client import PermissionDenied, RunInfo


@dataclass
class _Schema:
    owner: str
    grants: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class _Volume:
    owner: str
    grants: dict[str, set[str]] = field(default_factory=dict)


class NotebookContext:
    """What a fake notebook run may do. All access is checked against the run-as principal."""

    def __init__(self, fake: "FakeDatabricks", run_as: str, params: dict[str, str]):
        self.fake, self.run_as, self.params = fake, run_as, params
        self.exit_value: str | None = None
        self.temp_views: dict[str, list[dict]] = {}

    def read_table(self, table: str) -> list[dict]:
        return self.fake.read_table(table, as_principal=self.run_as)

    def write_table(self, table: str, rows: list[dict], mode: str = "overwrite") -> None:
        self.fake.write_table(table, rows, as_principal=self.run_as, mode=mode)

    def put_file(self, path: str, data: bytes) -> None:
        self.fake.put_file(path, data, as_principal=self.run_as)

    def exit(self, value: str) -> None:
        self.exit_value = value


Executor = Callable[[str, NotebookContext], None]


class FakeDatabricks:
    synthetic = True

    def __init__(self, admin: str = "workspace-admin", catalog: str = "poc_dev") -> None:
        self.admin, self.catalog = admin, catalog
        self.catalog_grants: dict[str, set[str]] = {}
        self.schemas: dict[str, _Schema] = {}
        self.volumes: dict[str, _Volume] = {}
        self.tables: dict[str, list[dict]] = {}
        self.files: dict[str, bytes] = {}
        self.notebooks: dict[str, str] = {}
        self.runs: dict[str, RunInfo] = {}
        self.run_as_allowed: dict[str, set[str]] = {}  # principal -> run-as identities it may use
        self.executor: Executor | None = None
        self.auto_complete = True
        self._ids = itertools.count(1000)
        self._lock = threading.RLock()
        self.sql_log: list[tuple[str, str]] = []
        self._paths: dict[str, str] = {}

    # ------------------------------------------------------------------ admin setup
    def grant_catalog(self, principal: str, *privs: str) -> None:
        self.catalog_grants.setdefault(principal, set()).update(p.upper() for p in privs)

    def allow_run_as(self, principal: str, *identities: str) -> None:
        self.run_as_allowed.setdefault(principal, set()).update(identities)

    # ------------------------------------------------------------------ privilege checks
    def _schema_of(self, name: str) -> str:
        parts = name.replace("`", "").split(".")
        if len(parts) != 3:
            raise ValueError(f"expected catalog.schema.name, got {name}")
        return ".".join(parts[:2])

    def _has(self, principal: str, schema: str, priv: str) -> bool:
        s = self.schemas.get(schema)
        if s is None:
            return False
        if principal in (s.owner, self.admin):
            return True
        g = s.grants.get(principal, set())
        return "USE SCHEMA" in g and priv in g

    def _vol_has(self, principal: str, volume: str, priv: str) -> bool:
        v = self.volumes.get(volume)
        if v is None:
            return False
        if principal in (v.owner, self.admin):
            return True
        schema = ".".join(volume.split(".")[:2])
        return priv in v.grants.get(principal, set()) and "USE SCHEMA" in self.schemas[schema].grants.get(principal, set())

    # ------------------------------------------------------------------ SQL (provisioning subset)
    def execute_sql(self, statement: str, *, as_principal: str) -> None:
        with self._lock:
            self.sql_log.append((as_principal, statement))
            s = " ".join(statement.strip().rstrip(";").split())
            m = re.fullmatch(r"(?i)CREATE SCHEMA IF NOT EXISTS ([\w.]+)", s)
            if m:
                name = m.group(1)
                if name.split(".")[0] != self.catalog:
                    raise PermissionDenied(f"{as_principal} has no rights on catalog {name.split('.')[0]}")
                if not {"USE CATALOG", "CREATE SCHEMA"} <= self.catalog_grants.get(as_principal, set()):
                    raise PermissionDenied(f"{as_principal} lacks CREATE SCHEMA on {self.catalog}")
                self.schemas.setdefault(name, _Schema(owner=as_principal))
                return
            m = re.fullmatch(r"(?i)CREATE VOLUME IF NOT EXISTS ([\w.]+)", s)
            if m:
                name = m.group(1)
                schema = ".".join(name.split(".")[:2])
                if schema not in self.schemas or self.schemas[schema].owner != as_principal:
                    raise PermissionDenied(f"{as_principal} cannot create volumes in {schema}")
                self.volumes.setdefault(name, _Volume(owner=as_principal))
                return
            m = re.fullmatch(r"(?i)GRANT (.+) ON (SCHEMA|VOLUME) ([\w.]+) TO `?([^`]+)`?", s)
            if m:
                privs = {p.strip().upper() for p in m.group(1).split(",")}
                kind, name, who = m.group(2).upper(), m.group(3), m.group(4)
                target = self.schemas.get(name) if kind == "SCHEMA" else self.volumes.get(name)
                if target is None:
                    raise ValueError(f"{kind.lower()} {name} does not exist")
                if target.owner != as_principal and as_principal != self.admin:
                    raise PermissionDenied(f"{as_principal} does not own {name}")
                target.grants.setdefault(who, set()).update(privs)
                return
            raise ValueError(f"fake SQL engine does not support: {statement}")

    def grants_on(self, name: str) -> dict[str, set[str]]:
        obj = self.schemas.get(name) or self.volumes.get(name)
        return {k: set(v) for k, v in (obj.grants if obj else {}).items()}

    # ------------------------------------------------------------------ tables
    def write_table(self, table: str, rows: list[dict], *, as_principal: str, mode: str = "overwrite") -> None:
        schema = self._schema_of(table)
        exists = table in self.tables
        need = "MODIFY" if exists else "CREATE TABLE"
        if not self._has(as_principal, schema, need):
            raise PermissionDenied(f"{as_principal} lacks {need} on {schema}")
        with self._lock:
            if mode == "overwrite" or not exists:
                self.tables[table] = [dict(r) for r in rows]
            else:
                self.tables[table].extend(dict(r) for r in rows)

    def read_table(self, table: str, *, as_principal: str) -> list[dict]:
        schema = self._schema_of(table)
        if not self._has(as_principal, schema, "SELECT"):
            raise PermissionDenied(f"{as_principal} lacks SELECT on {schema}")
        if table not in self.tables:
            raise KeyError(f"table {table} not found")
        return [dict(r) for r in self.tables[table]]

    def table_exists(self, table: str) -> bool:
        return table in self.tables

    # ------------------------------------------------------------------ volumes
    @staticmethod
    def _volume_of(path: str) -> str:
        m = re.match(r"^/Volumes/([^/]+)/([^/]+)/([^/]+)/", path)
        if not m:
            raise ValueError(f"not a volume path: {path}")
        return ".".join(m.groups())

    def put_file(self, path: str, data: bytes, *, as_principal: str) -> None:
        vol = self._volume_of(path)
        if not self._vol_has(as_principal, vol, "WRITE VOLUME"):
            raise PermissionDenied(f"{as_principal} lacks WRITE VOLUME on {vol}")
        self.files[path] = bytes(data)

    def read_file(self, path: str, *, as_principal: str) -> bytes:
        vol = self._volume_of(path)
        if not self._vol_has(as_principal, vol, "READ VOLUME"):
            raise PermissionDenied(f"{as_principal} lacks READ VOLUME on {vol}")
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    # ------------------------------------------------------------------ workspace
    def import_notebook(self, path: str, source: str, *, as_principal: str) -> None:
        self.notebooks[path] = source

    def notebook_source(self, path: str) -> str:
        return self.notebooks[path]

    # ------------------------------------------------------------------ jobs
    def submit_run(self, *, notebook_path: str, params: dict[str, str], run_as: str, idempotency_key: str,
                   timeout_seconds: int, as_principal: str) -> str:
        with self._lock:
            existing = self.find_run_by_key(idempotency_key, as_principal=as_principal)
            if existing:
                return existing.run_id
            if run_as not in self.run_as_allowed.get(as_principal, set()):
                raise PermissionDenied(f"{as_principal} may not launch jobs as {run_as}")
            if notebook_path not in self.notebooks:
                raise ValueError(f"notebook {notebook_path} not imported")
            rid = str(next(self._ids))
            self.runs[rid] = RunInfo(rid, "PENDING", run_as=run_as, idempotency_key=idempotency_key, params=dict(params))
            self._paths[rid] = notebook_path
            return rid

    def _execute(self, info: RunInfo) -> None:
        ctx = NotebookContext(self, info.run_as or "", info.params)
        info.state = "RUNNING"
        try:
            if self.executor is None:
                raise RuntimeError("no executor configured for the fake workspace")
            self.executor(self.notebooks[self._paths[info.run_id]], ctx)
            info.state, info.result_state, info.exit_value = "TERMINATED", "SUCCESS", ctx.exit_value
        except PermissionDenied as e:
            info.state, info.result_state, info.error = "TERMINATED", "FAILED", f"PERMISSION_DENIED: {e}"
        except Exception as e:  # noqa: BLE001 - surfaced as the job's error trace
            info.state, info.result_state, info.error = "TERMINATED", "FAILED", f"{type(e).__name__}: {e}"

    def get_run(self, run_id: str, *, as_principal: str) -> RunInfo:
        with self._lock:
            info = self.runs[run_id]
            if info.state == "PENDING" and self.auto_complete:
                self._execute(info)
            return RunInfo(**vars(info))

    def cancel_run(self, run_id: str, *, as_principal: str) -> None:
        with self._lock:
            info = self.runs[run_id]
            if info.state in {"PENDING", "RUNNING"}:
                info.state, info.result_state = "TERMINATED", "CANCELED"

    def find_run_by_key(self, idempotency_key: str, *, as_principal: str) -> RunInfo | None:
        for r in self.runs.values():
            if r.idempotency_key == idempotency_key:
                return r
        return None
