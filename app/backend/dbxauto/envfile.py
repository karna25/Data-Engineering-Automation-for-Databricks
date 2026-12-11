"""Local configuration file (`.env` at the repository root).

- `ensure_env_file` creates `.env` from `.env.example` only when `.env` does not exist. It never overwrites.
- `load_env_file` reads `.env` into the process environment when the backend starts. Values in `.env` take precedence
  over variables inherited from the shell, so a stale variable set once in PowerShell cannot silently win. The names of
  overridden variables are reported; values never are.
- `set_env_value` fills a key that is empty or a placeholder. It refuses to replace a real value.

Secret values are never printed, logged or returned by anything in this module except `os.environ` itself.
"""
from __future__ import annotations

import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
ENV_PATH = REPO_ROOT / ".env"
EXAMPLE_PATH = REPO_ROOT / ".env.example"

SECRET_KEYS = {"ANTHROPIC_API_KEY", "DBX_ORCHESTRATOR_CLIENT_SECRET", "DATABRICKS_CLIENT_SECRET", "DATABRICKS_TOKEN"}
_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
_PLACEHOLDER = re.compile(r"^<[^>]*>$|^(changeme|set-locally|todo|xxx+)$", re.IGNORECASE)


def is_placeholder(value: str | None) -> bool:
    """True for an empty value or a template placeholder such as `<set-locally>`."""
    if value is None:
        return True
    v = value.strip()
    return v == "" or bool(_PLACEHOLDER.match(v)) or ("<" in v and ">" in v)


def _unquote(raw: str) -> str:
    v = raw.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    # Strip an inline comment that follows whitespace (KEY=value  # note).
    return re.split(r"\s+#", v, maxsplit=1)[0].strip()


def parse_env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = _LINE.match(line)
        if m:
            out[m.group(1)] = _unquote(m.group(2))
    return out


@dataclass
class EnvLoad:
    path: Path
    found: bool
    loaded: list[str] = field(default_factory=list)        # keys set from .env (names only)
    overridden: list[str] = field(default_factory=list)    # keys whose inherited value .env replaced (names only)
    placeholders: list[str] = field(default_factory=list)  # keys left as placeholders, so code defaults apply


def ensure_env_file(env_path: Path = ENV_PATH, example_path: Path = EXAMPLE_PATH) -> bool:
    """Create `.env` from `.env.example` if, and only if, `.env` is missing. Returns True when it created the file."""
    if env_path.exists():
        return False
    if not example_path.exists():
        raise FileNotFoundError(f"{example_path} is missing, so {env_path.name} cannot be created")
    shutil.copyfile(example_path, env_path)
    return True


def load_env_file(env_path: Path = ENV_PATH, environ: dict | None = None) -> EnvLoad:
    """Load `.env` into the environment. Placeholder values are skipped so code defaults apply, and are reported."""
    environ = os.environ if environ is None else environ
    res = EnvLoad(env_path, env_path.exists())
    if not res.found:
        return res
    for key, value in parse_env(env_path.read_text(encoding="utf-8-sig")).items():
        if is_placeholder(value):
            res.placeholders.append(key)
            continue
        if key in environ and environ[key] != value:
            res.overridden.append(key)
        environ[key] = value
        res.loaded.append(key)
    # Compatibility names: the Databricks SDK reads DATABRICKS_*; this project's file uses DBX_*.
    for ours, sdk in (("DBX_HOST", "DATABRICKS_HOST"), ("DBX_ORCHESTRATOR_CLIENT_ID", "DATABRICKS_CLIENT_ID"),
                      ("DBX_ORCHESTRATOR_CLIENT_SECRET", "DATABRICKS_CLIENT_SECRET")):
        if ours in res.loaded:
            environ[sdk] = environ[ours]
    return res


def set_env_value(key: str, value: str, env_path: Path = ENV_PATH) -> None:
    """Fill one key in `.env`. Refuses to replace a value that is already set (not empty and not a placeholder)."""
    lines = env_path.read_text(encoding="utf-8-sig").splitlines() if env_path.exists() else []
    for i, line in enumerate(lines):
        m = _LINE.match(line)
        if m and m.group(1) == key:
            if not is_placeholder(_unquote(m.group(2))):
                raise ValueError(f"{key} is already set in {env_path.name}; it was not changed")
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def describe(load: EnvLoad) -> list[str]:
    """Startup lines about the configuration file. Key names only, never values."""
    if not load.found:
        return [f"No {load.path.name} at {load.path}; built-in defaults are used (fake workspace, no paid calls)."]
    out = [f"Configuration loaded from {load.path} ({len(load.loaded)} settings)."]
    if load.overridden:
        out.append("Values from .env replaced variables inherited from the shell: " + ", ".join(sorted(load.overridden)))
    if load.placeholders:
        out.append("Still placeholders in .env (built-in defaults or 'not configured' apply): " + ", ".join(sorted(load.placeholders)))
    return out


class ConfigurationError(RuntimeError):
    """A setting that a switched-on feature needs is missing. The message names the setting, never its value."""


def switch_on(name: str, environ: dict | None = None) -> bool:
    environ = os.environ if environ is None else environ
    return str(environ.get(name, "false")).strip().lower() == "true"


def missing_for_enabled_features(environ: dict | None = None) -> list[str]:
    """Settings that are required by a feature switched on in the environment but are unset or placeholders."""
    environ = os.environ if environ is None else environ
    missing: list[str] = []
    if switch_on("DBX_LIVE_ENABLED", environ):
        for key in ("DBX_HOST", "DBX_ORCHESTRATOR_CLIENT_ID", "DBX_ORCHESTRATOR_CLIENT_SECRET",
                    "DBX_DEVELOPMENT_APP_ID", "DBX_QA_APP_ID"):
            if is_placeholder(environ.get(key)):
                missing.append(key)
    if switch_on("DBXAUTO_PAID_CALLS", environ) and is_placeholder(environ.get("ANTHROPIC_API_KEY")):
        # An `ant auth login` profile also works; the readiness check reports which one is in use.
        missing.append("ANTHROPIC_API_KEY (or an `ant auth login` profile)")
    return missing


def bootstrap(*, create: bool = True, echo=print, env_path: Path | None = None, example_path: Path | None = None) -> EnvLoad:
    """Startup hook for the backend and the command-line tools: create `.env` if missing, load it, report key names.

    Live Databricks and paid Claude calls stay off unless switched on in `.env`. When a switched-on feature lacks a
    setting, a warning names the setting; the feature itself refuses to run (it never falls back to a placeholder).
    """
    env_path = env_path or ENV_PATH
    example_path = example_path or EXAMPLE_PATH
    if create and not env_path.exists() and example_path.exists():
        ensure_env_file(env_path, example_path)
        echo(f"Created {env_path} from {example_path.name}. Secrets are still placeholders; nothing live or paid is enabled.")
    load = load_env_file(env_path)
    for line in describe(load):
        echo(line)
    for key in missing_for_enabled_features():
        echo(f"WARNING: a switched-on feature needs {key}, which is not set in .env. That feature will refuse to run.")
    return load
