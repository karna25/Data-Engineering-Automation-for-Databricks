"""Databricks access layer: a client protocol, an in-memory fake for offline work, and a guarded live adapter."""
from .client import DatabricksClient, PermissionDenied, RunInfo  # noqa: F401
from .fake import FakeDatabricks  # noqa: F401
