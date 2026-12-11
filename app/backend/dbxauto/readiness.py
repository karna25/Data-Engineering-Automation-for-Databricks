"""Configuration readiness check.

    python -m dbxauto.readiness            # offline checks of the local configuration (default)
    python -m dbxauto.readiness --json     # same, as JSON
    python -m dbxauto.readiness --live     # also asks for the live checks; they answer BLOCKED_LIVE until authorized

Offline checks read the environment (the root .env is loaded first) and never contact Databricks or Anthropic.
Compute, catalog access and service-principal permissions can only be confirmed by the live permission check, which
needs the person's explicit authorization; until then they are reported as UNVERIFIED, never as passing.
Secret values are never printed: only whether a secret is set.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import LEGACY_WORKSPACE_ROOTS, PRICES, Settings
from .envfile import ENV_PATH, is_placeholder, switch_on

PASS, WARN, FAIL, UNVERIFIED, BLOCKED = "PASS", "WARN", "FAIL", "UNVERIFIED", "BLOCKED_LIVE"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
_HOST = re.compile(r"^https://[A-Za-z0-9.-]+\.(cloud\.databricks\.com|azuredatabricks\.net|gcp\.databricks\.com)/?$")
_CATALOG = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,254}$")


@dataclass
class Check:
    area: str
    name: str
    status: str
    detail: str


def _anthropic_profile_present(home: Path | None = None) -> bool:
    home = home or Path.home()
    candidates = [home / ".config" / "anthropic", Path(os.environ.get("APPDATA", "")) / "anthropic" if os.environ.get("APPDATA") else None]
    return any(p is not None and p.is_dir() and any(p.iterdir()) for p in candidates)


def run_checks(environ: dict | None = None, *, env_path: Path = ENV_PATH, live: bool = False,
               settings: Settings | None = None) -> list[Check]:
    env = os.environ if environ is None else environ
    s = settings or Settings()
    out: list[Check] = []
    add = lambda *a: out.append(Check(*a))  # noqa: E731

    # ---------------------------------------------------------------- configuration file
    add("config", ".env file", PASS if env_path.exists() else WARN,
        f"found at {env_path}" if env_path.exists() else f"{env_path} is missing; START_POC.cmd creates it from .env.example")

    # ---------------------------------------------------------------- Databricks settings
    host = env.get("DBX_HOST") or env.get("DATABRICKS_HOST")
    if is_placeholder(host):
        add("databricks", "DBX_HOST", FAIL, "not set; live access cannot be configured")
    elif not _HOST.match(host.strip()):
        add("databricks", "DBX_HOST", FAIL, "not a Databricks workspace URL (expected https://<workspace>.cloud.databricks.com)")
    else:
        add("databricks", "DBX_HOST", PASS, host.strip().rstrip("/"))

    ids = {}
    for key in ("DBX_ORCHESTRATOR_CLIENT_ID", "DBX_DEVELOPMENT_APP_ID", "DBX_QA_APP_ID"):
        v = env.get(key)
        if is_placeholder(v):
            add("databricks", key, FAIL, "not set; the fake workspace uses a sample identity")
        elif not _UUID.match(v.strip()):
            add("databricks", key, FAIL, "not an application ID (UUID)")
        else:
            ids[key] = v.strip().lower()
            add("databricks", key, PASS, v.strip())
    if len(ids) == 3:
        distinct = len(set(ids.values())) == 3
        add("databricks", "separate principals", PASS if distinct else FAIL,
            "orchestrator, Development and QA are three different principals" if distinct
            else "two roles share one principal; QA isolation needs three separate principals")

    secret = env.get("DBX_ORCHESTRATOR_CLIENT_SECRET") or env.get("DATABRICKS_CLIENT_SECRET")
    add("databricks", "DBX_ORCHESTRATOR_CLIENT_SECRET", PASS if not is_placeholder(secret) else WARN,
        "set (value not shown)" if not is_placeholder(secret)
        else "not set; needed only for live access (START_POC.cmd --setup-secrets asks for it)")

    add("databricks", "DBX_CATALOG", PASS if _CATALOG.match(s.catalog) else FAIL,
        s.catalog if _CATALOG.match(s.catalog) else f"{s.catalog!r} is not a valid catalog name")
    raw_root = (env.get("DBX_WORKSPACE_ROOT") or "").strip()
    if raw_root in LEGACY_WORKSPACE_ROOTS:
        add("databricks", "DBX_WORKSPACE_ROOT", WARN,
            f"the old sample root {raw_root} is set in .env; {s.workspace_root} is used instead. Update .env to remove this warning")
    elif not s.workspace_root.startswith("/Workspace/") or ".." in s.workspace_root:
        add("databricks", "DBX_WORKSPACE_ROOT", FAIL, f"{s.workspace_root} must be an absolute /Workspace/ path")
    else:
        add("databricks", "DBX_WORKSPACE_ROOT", PASS, s.workspace_root)

    # ---------------------------------------------------------------- model
    model = s.model_id
    if "DBXAUTO_MODEL" in env and not is_placeholder(env.get("DBXAUTO_MODEL")) and is_placeholder(env.get("DBXAUTO_MODEL_ID")):
        add("model", "DBXAUTO_MODEL_ID", WARN, "only the old name DBXAUTO_MODEL is set; it is used, but rename it to DBXAUTO_MODEL_ID")
    add("model", "model ID", PASS if model in PRICES else FAIL,
        f"{model} (in the local price table; prices are estimates to re-check before paid use)" if model in PRICES
        else f"{model} has no entry in the price table, so the per-run budget check cannot run")
    add("model", "API availability", UNVERIFIED,
        "the model ID is not yet confirmed against the Anthropic API; that lookup needs authorization")
    key = env.get("ANTHROPIC_API_KEY")
    if not is_placeholder(key):
        add("model", "Anthropic credentials", PASS, "ANTHROPIC_API_KEY is set (value not shown)")
    elif _anthropic_profile_present():
        add("model", "Anthropic credentials", PASS, "an `ant auth login` profile is present")
    else:
        add("model", "Anthropic credentials", WARN, "not set; needed only for paid calls (ant auth login, or ANTHROPIC_API_KEY in .env)")
    add("model", "budget and token caps", PASS,
        f"configured per-run model budget with prechecks; up to {s.caps.max_output_tokens_per_request} output tokens per request")

    # ---------------------------------------------------------------- switches
    live_on, paid_on, agent_on = switch_on("DBX_LIVE_ENABLED", env), switch_on("DBXAUTO_PAID_CALLS", env), switch_on("DBXAUTO_AGENT_PHASE", env)
    add("switches", "DBX_LIVE_ENABLED", WARN if live_on else PASS,
        "true: live access is requested, but the live adapter stays inert until the live check is authorized" if live_on
        else "false (fake workspace, synthetic data)")
    add("switches", "DBXAUTO_PAID_CALLS", WARN if paid_on else PASS,
        "true: paid model calls are enabled for runs you approve" if paid_on else "false (no paid model calls)")
    add("switches", "DBXAUTO_AGENT_PHASE", PASS, "true" if agent_on else "false (agent workflow off)")
    if paid_on and not agent_on:
        add("switches", "agent workflow", WARN, "paid calls are on but DBXAUTO_AGENT_PHASE is false, so nothing will call the model")

    # ---------------------------------------------------------------- live-only checks
    live_status = BLOCKED if live else UNVERIFIED
    why = ("needs the live permission check, which requires your explicit authorization; the live adapter is inert in this build"
           if live else "confirmed only by the authorized live permission check")
    add("live", "approved compute", live_status, f"{s.compute_profile}: {why}")
    add("live", "catalog access", live_status, f"{s.catalog}: {why}")
    add("live", "service-principal permissions", live_status, f"orchestrator, Development and QA grants: {why}")
    add("live", "workspace folder", live_status, f"{s.workspace_root}: {why}")
    return out


def summary(checks: list[Check]) -> str:
    counts = {k: sum(c.status == k for c in checks) for k in (PASS, WARN, FAIL, UNVERIFIED, BLOCKED)}
    if counts[FAIL]:
        verdict = "NOT READY: fix the FAIL lines above"
    elif counts[BLOCKED] or counts[UNVERIFIED]:
        verdict = "READY OFFLINE: live checks need explicit authorization"
    else:
        verdict = "READY"
    return verdict + " (" + ", ".join(f"{v} {k}" for k, v in counts.items() if v) + ")"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Check the local configuration. Never prints secret values.")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--live", action="store_true", help="request the live checks (BLOCKED_LIVE until authorized)")
    a = ap.parse_args(argv)
    from .envfile import bootstrap
    bootstrap(create=False, echo=(lambda line: None) if a.json else (lambda line: print(f"[config] {line}")))
    checks = run_checks(live=a.live)
    if a.json:
        print(json.dumps({"checks": [asdict(c) for c in checks], "summary": summary(checks)}, indent=2))
    else:
        width = max(len(c.name) for c in checks)
        for c in checks:
            print(f"  {c.status:<12} {c.area:<11} {c.name:<{width}}  {c.detail}")
        print(summary(checks))
    if any(c.status == FAIL for c in checks):
        return 1
    return 2 if a.live else 0


if __name__ == "__main__":
    sys.exit(main())
