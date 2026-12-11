"""Live-readiness preflight: read-only checks against the real Databricks workspace and the Anthropic API.

    START_POC.cmd --preflight                 (recommended; installs the Databricks SDK on first use)
    python -m dbxauto.preflight [--json] [--skip-databricks] [--skip-claude]

Opt-in only: nothing in the app runs it automatically. It makes read-only, non-billable calls and nothing else:

  Databricks  OAuth token for the orchestrator, current identity, workspace ID, service-principal lookups,
              run-as role reads, catalog lookup and effective grants, workspace folder status and permissions,
              SQL warehouse listing (a serverless indicator). No job, cluster, schema, folder or grant is created.
  Anthropic   model lookup (models.retrieve / models.list), which is not billed. No message is sent.

Every blocker comes with a specific fix. Secret values are never printed, logged or written to the report; any text
from an error message is scrubbed of them first. The live adapter used by runs stays inert: passing the preflight
does not enable live runs or paid calls.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from .config import PRICE_TABLE_VERSION, PRICES, Settings
from .envfile import SECRET_KEYS, is_placeholder

PASS, WARN, BLOCKER, UNVERIFIED, MANUAL = "PASS", "WARN", "BLOCKER", "UNVERIFIED", "MANUAL"

# Standing grants from docs/platform/unity-catalog-permissions.md
REQUIRED_CATALOG = {"orchestrator": {"USE_CATALOG", "CREATE_SCHEMA"}, "development": {"USE_CATALOG"}, "qa": {"USE_CATALOG"}}
# Privileges on the whole catalog that would break containment or QA independence for run-as principals.
TOO_BROAD = {"ALL_PRIVILEGES", "MANAGE", "MODIFY", "CREATE_SCHEMA", "CREATE_TABLE", "CREATE_VOLUME", "WRITE_VOLUME", "CREATE_FUNCTION"}
# Only the User role lets a principal bind another as a job run-as: live run r202612116itz was refused with
# servicePrincipal.manager alone ("must have 'servicePrincipal.user' role on the service principal").
RUN_AS_ROLES = {"roles/servicePrincipal.user"}
# A minimal two-object workflow at the request cap: planning, then per object Development + QA generation with
# up to two repair rounds each. Used only to check that the configured budget can cover a realistic run.
BASELINE_INPUT_TOKENS = 20_000


@dataclass
class Finding:
    area: str
    name: str
    status: str
    detail: str
    fix: str = ""


class Scrubber:
    """Removes secret values from any text before it is shown or saved."""

    def __init__(self, environ) -> None:
        self.values = sorted({environ.get(k, "") for k in SECRET_KEYS if not is_placeholder(environ.get(k))}, key=len, reverse=True)

    def __call__(self, text: object) -> str:
        out = str(text)
        for v in self.values:
            if len(v) >= 4:
                out = out.replace(v, "***")
        out = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}", r"\1***", out)
        return out[:400]


def _v(x) -> str:
    return str(getattr(x, "value", x) or "")


def _err_kind(exc: Exception) -> str:
    name = type(exc).__name__
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if name in {"PermissionDenied", "PermissionDeniedError"} or status == 403:
        return "denied"
    if name in {"NotFound", "ResourceDoesNotExist", "NotFoundError"} or status == 404:
        return "missing"
    if name in {"Unauthenticated", "AuthenticationError"} or status == 401:
        return "auth"
    return "other"


# ------------------------------------------------------------------------------------------------ Databricks
def workspace_client(s: Settings, environ):
    """OAuth machine-to-machine as the orchestrator. Explicit arguments, so ~/.databrickscfg profiles are not used."""
    from databricks.sdk import WorkspaceClient

    return WorkspaceClient(host=s.host, client_id=s.orchestrator_id,
                           client_secret=environ.get("DBX_ORCHESTRATOR_CLIENT_SECRET") or environ.get("DATABRICKS_CLIENT_SECRET"),
                           auth_type="oauth-m2m", product="databricks-automation-preflight", product_version="1")


def check_databricks(w, s: Settings, environ, scrub: Scrubber) -> list[Finding]:
    out: list[Finding] = []
    add = lambda *a: out.append(Finding(*a))  # noqa: E731
    roles = {"orchestrator": s.orchestrator_id, "development": s.development_id, "qa": s.qa_id}

    # ---- authentication and identity
    try:
        me = w.current_user.me()
    except Exception as e:  # noqa: BLE001
        kind = _err_kind(e)
        fix = ("Check DBX_ORCHESTRATOR_CLIENT_ID and DBX_ORCHESTRATOR_CLIENT_SECRET in .env. Create a new OAuth secret "
               "for the orchestrator service principal (Workspace settings > Identity and access > Service principals > "
               "orchestrator > Secrets) and save it with START_POC.cmd --setup-secrets after clearing the old value. "
               "Also confirm DBX_HOST is this workspace's URL.")
        if kind == "other":
            fix = "Check DBX_HOST and your network or proxy settings, then run the preflight again. " + fix
        add("databricks", "OAuth sign-in as orchestrator", BLOCKER, f"sign-in failed: {scrub(e)}", fix)
        return out  # nothing else can be checked without a token
    who = (me.user_name or "").lower()
    if who == s.orchestrator_id.lower():
        add("databricks", "OAuth sign-in as orchestrator", PASS, f"signed in as {me.display_name or who}")
    else:
        add("databricks", "OAuth sign-in as orchestrator", BLOCKER,
            f"the credentials belong to {who or 'an unknown identity'}, not the orchestrator {s.orchestrator_id}",
            "Use the OAuth secret of the orchestrator service principal, not a personal token or another principal's secret.")
    if not any(_v(e.value) == "workspace-access" for e in (me.entitlements or [])) and me.entitlements is not None:
        add("databricks", "orchestrator workspace access", WARN, "the 'workspace-access' entitlement is not listed for the orchestrator",
            "A workspace admin enables Workspace access for the orchestrator (Service principals > orchestrator > Configurations).")
    if any((g.display or "").lower() == "admins" for g in (me.groups or [])):
        add("databricks", "orchestrator least privilege", WARN, "the orchestrator is a workspace admin",
            "Remove the orchestrator from the 'admins' group; it needs only the standing grants in docs/platform/unity-catalog-permissions.md.")
    else:
        add("databricks", "orchestrator least privilege", PASS, "the orchestrator is not a workspace admin")

    expected_ws = (environ.get("DBX_WORKSPACE_ID") or "").strip()
    if expected_ws and not is_placeholder(expected_ws):
        try:
            got = str(w.get_workspace_id())
            add("databricks", "workspace ID", PASS if got == expected_ws else BLOCKER, f"connected to workspace {got}",
                "" if got == expected_ws else f"DBX_HOST points to workspace {got}, but DBX_WORKSPACE_ID is {expected_ws}. Fix whichever is wrong.")
        except Exception as e:  # noqa: BLE001
            add("databricks", "workspace ID", WARN, f"could not read the workspace ID: {scrub(e)}", "Not required; the other checks still apply.")

    # ---- run-as principals exist in this workspace
    for role in ("development", "qa"):
        app_id = roles[role]
        try:
            found = list(w.service_principals.list(filter=f'applicationId eq "{app_id}"'))
        except Exception as e:  # noqa: BLE001
            add("databricks", f"{role} principal in workspace", UNVERIFIED, f"the orchestrator cannot list service principals: {scrub(e)}",
                f"A workspace admin confirms that {app_id} is added to this workspace (Workspace settings > Identity and access > Service principals).")
            continue
        if not found:
            add("databricks", f"{role} principal in workspace", BLOCKER, f"{app_id} is not a service principal of this workspace",
                f"A workspace admin adds the {role} service principal ({app_id}) to this workspace, or DBX_{'DEVELOPMENT' if role == 'development' else 'QA'}_APP_ID is corrected in .env.")
        elif found[0].active is False:
            add("databricks", f"{role} principal in workspace", BLOCKER, f"{app_id} is deactivated", "A workspace admin activates it.")
        else:
            add("databricks", f"{role} principal in workspace", PASS, f"{found[0].display_name or app_id} is active")

    # ---- orchestrator may launch jobs as Development and QA (Service Principal: User role)
    account = (environ.get("DBX_ACCOUNT_ID") or "").strip()
    for role in ("development", "qa"):
        app_id = roles[role]
        name = f"job run-as: {role}"
        fix = (f"An admin grants the orchestrator the 'Service principal: User' role on the {role} principal "
               f"(Workspace settings > Identity and access > Service principals > {role} > Permissions > Grant access > orchestrator > Service principal: User).")
        if is_placeholder(account):
            add("databricks", name, UNVERIFIED, "not readable without the Databricks account ID",
                "Add DBX_ACCOUNT_ID=<account id> to .env (Account console > top-right menu shows it) so the preflight can read the role, or confirm it manually. " + fix)
            continue
        try:
            rs = w.account_access_control_proxy.get_rule_set(name=f"accounts/{account}/servicePrincipals/{app_id}/ruleSets/default", etag="")
            ok = any(r.role in RUN_AS_ROLES and f"servicePrincipals/{s.orchestrator_id}" in (r.principals or []) for r in (rs.grant_rules or []))
            add("databricks", name, PASS if ok else BLOCKER,
                "the orchestrator holds the Service principal: User role" if ok else "the orchestrator lacks the Service principal: User role on this principal (Manager alone is not enough)", "" if ok else fix)
        except Exception as e:  # noqa: BLE001
            add("databricks", name, UNVERIFIED, f"could not read the role: {scrub(e)}", fix)

    # ---- Unity Catalog
    try:
        cat = w.catalogs.get(s.catalog)
        add("unity catalog", f"catalog {s.catalog}", PASS, f"exists (owner {cat.owner or 'not shown'})")
    except Exception as e:  # noqa: BLE001
        kind = _err_kind(e)
        add("unity catalog", f"catalog {s.catalog}", BLOCKER,
            "does not exist or is not visible to the orchestrator" if kind in {"missing", "denied"} else f"lookup failed: {scrub(e)}",
            f"A metastore admin creates catalog {s.catalog} (or sets DBX_CATALOG to an existing one) and runs: "
            f"GRANT USE CATALOG, CREATE SCHEMA ON CATALOG {s.catalog} TO `{s.orchestrator_id}`;")
        cat = None
    if cat is not None:
        for role, app_id in roles.items():
            label = f"grants on {s.catalog}: {role}"
            try:
                eff = w.grants.get_effective("catalog", s.catalog, principal=app_id)
                privs = {_v(p.privilege) for a in (eff.privilege_assignments or []) for p in (a.privileges or [])}
            except Exception as e:  # noqa: BLE001
                add("unity catalog", label, UNVERIFIED, f"could not read effective grants: {scrub(e)}",
                    f"A catalog owner checks: SHOW GRANTS `{app_id}` ON CATALOG {s.catalog};")
                continue
            need = REQUIRED_CATALOG[role]
            missing = sorted(need - privs - ({"USE_CATALOG", "CREATE_SCHEMA"} if "ALL_PRIVILEGES" in privs else set()))
            if missing:
                add("unity catalog", label, BLOCKER, f"missing {', '.join(m.replace('_', ' ') for m in missing)}",
                    f"GRANT {', '.join(m.replace('_', ' ') for m in missing)} ON CATALOG {s.catalog} TO `{app_id}`;  "
                    "(if it is granted through a group, the preflight cannot see it; confirm with SHOW GRANTS)")
            else:
                add("unity catalog", label, PASS, "has " + ", ".join(p.replace("_", " ") for p in sorted(need)))
            if role in {"development", "qa"} and (privs & TOO_BROAD):
                broad = ", ".join(sorted(p.replace("_", " ") for p in privs & TOO_BROAD))
                add("unity catalog", f"containment: {role}", BLOCKER,
                    f"holds {broad} on the whole catalog, which breaks run isolation{' and QA independence' if role == 'qa' else ''}",
                    f"REVOKE {broad} ON CATALOG {s.catalog} FROM `{app_id}`;  Per-run schema grants are applied by the orchestrator.")

    # ---- workspace folder
    root = s.workspace_root
    info, used_path = None, root
    for path in (root, root.removeprefix("/Workspace")):
        try:
            info, used_path = w.workspace.get_status(path), path
            break
        except Exception as e:  # noqa: BLE001
            last = e
    if info is None:
        kind = _err_kind(last)
        add("workspace", "run folder", BLOCKER,
            f"{root} does not exist" if kind == "missing" else f"{root} is not readable: {scrub(last)}",
            f"Create the folder {root} in the workspace UI (Workspace > Shared > Create > Folder), then Share > add the "
            "orchestrator service principal with Can manage. The preflight never creates it.")
    elif _v(info.object_type) != "DIRECTORY":
        add("workspace", "run folder", BLOCKER, f"{root} exists but is a {_v(info.object_type).lower()}, not a folder",
            "Point DBX_WORKSPACE_ROOT at a folder, or rename the object in the workspace.")
    else:
        add("workspace", "run folder", PASS, f"{root} exists")
        try:
            perms = w.workspace.get_permissions("directories", str(info.object_id))
            levels = {_v(p.permission_level) for a in (perms.access_control_list or [])
                      if (a.service_principal_name or a.user_name or "").lower() == s.orchestrator_id.lower()
                      for p in (a.all_permissions or [])}
            groups = sorted({a.group_name for a in (perms.access_control_list or []) if a.group_name and a.group_name.lower() == "users"})
            if groups:
                add("workspace", "run folder exposure", WARN,
                    "all workspace users can open notebooks in this folder (inherited from Shared), including Development and QA",
                    "Mitigated: each notebook's hash is checked again right before submission, and each run-as principal is granted "
                    "only its own notebook. For stricter isolation use a folder outside /Workspace/Shared that only the orchestrator "
                    "can manage, and set DBX_WORKSPACE_ROOT to it.")
            ok = "CAN_MANAGE" in levels
            add("workspace", "run folder permission", PASS if ok else BLOCKER,
                "the orchestrator has Can manage" if ok else f"the orchestrator has {', '.join(sorted(levels)) or 'no direct permission'}",
                "" if ok else f"Share {root} with the orchestrator service principal as Can manage (folder menu > Share).")
        except Exception as e:  # noqa: BLE001
            kind = _err_kind(e)
            add("workspace", "run folder permission", BLOCKER if kind == "denied" else UNVERIFIED,
                "the orchestrator cannot read the folder's permissions, so it does not have Can manage" if kind == "denied" else f"could not read: {scrub(e)}",
                f"Share {root} with the orchestrator service principal as Can manage (folder menu > Share).")

    # ---- SQL warehouse (provisioning DDL and Bronze loads)
    wh_fix = ("Create a small serverless SQL warehouse (SQL > SQL warehouses > Create: size 2X-Small, auto stop 5-10 minutes), "
              "give the orchestrator service principal Can use (warehouse > Permissions), and set DBX_WAREHOUSE_ID=<warehouse id> in .env.")
    if not s.warehouse_id:
        add("compute", "SQL warehouse", BLOCKER, "DBX_WAREHOUSE_ID is not set; live provisioning and Bronze loads run on a SQL warehouse", wh_fix)
    else:
        try:
            wh = w.warehouses.get(s.warehouse_id)
            notes = []
            if not getattr(wh, "enable_serverless_compute", False):
                notes.append("not serverless (slower start, may run longer)")
            if (wh.auto_stop_mins or 0) == 0 or (wh.auto_stop_mins or 0) > 10:
                notes.append(f"auto stop is {wh.auto_stop_mins or 'off'} minutes")
            add("compute", "SQL warehouse", WARN if notes else PASS, f"{wh.name or s.warehouse_id}" + (": " + "; ".join(notes) if notes else " is serverless with auto stop"),
                "Prefer a serverless warehouse with auto stop at 10 minutes or less to limit idle cost." if notes else "")
            try:
                perms = w.warehouses.get_permissions(s.warehouse_id)
                levels = {_v(p.permission_level) for a in (perms.access_control_list or [])
                          if (a.service_principal_name or a.user_name or "").lower() == s.orchestrator_id.lower() for p in (a.all_permissions or [])}
                ok = bool(levels & {"CAN_USE", "CAN_MANAGE", "IS_OWNER"})
                add("compute", "SQL warehouse access", PASS if ok else BLOCKER,
                    "the orchestrator can use the warehouse" if ok else "the orchestrator has no Can use permission on the warehouse",
                    "" if ok else "Warehouse > Permissions > add the orchestrator service principal with Can use.")
            except Exception as e:  # noqa: BLE001
                add("compute", "SQL warehouse access", UNVERIFIED, f"could not read warehouse permissions: {scrub(e)}",
                    "Confirm the orchestrator has Can use on the warehouse (warehouse > Permissions).")
        except Exception as e:  # noqa: BLE001
            add("compute", "SQL warehouse", BLOCKER, f"warehouse {s.warehouse_id} is not visible to the orchestrator: {scrub(e)}", wh_fix)

    # ---- compute
    if s.compute_profile != "serverless_jobs":
        add("compute", "compute profile", BLOCKER, f"{s.compute_profile} is not supported by the job-submission service",
            "Set DBX_COMPUTE_PROFILE=serverless_jobs in .env.")
    else:
        try:
            whs = list(w.warehouses.list())
            serverless_sql = any(getattr(x, "enable_serverless_compute", False) for x in whs)
            detail = ("serverless SQL warehouses exist, so serverless compute is enabled in this workspace" if serverless_sql
                      else "no serverless SQL warehouse is visible; serverless may still be enabled for jobs")
        except Exception as e:  # noqa: BLE001
            detail = f"warehouse listing not available to the orchestrator ({scrub(e)[:80]})"
        add("compute", "serverless jobs", UNVERIFIED, detail + ". Serverless jobs with a service-principal run-as can only be confirmed by a job run.",
            "A workspace admin confirms 'Serverless compute for workflows' is enabled (account console > Feature enablement). "
            "The first approved live run (Run 0) confirms it; that run is billable and needs your approval.")
    return out


# ------------------------------------------------------------------------------------------------ Anthropic
def anthropic_client():
    import anthropic

    return anthropic.Anthropic(max_retries=1, timeout=30)


def check_claude(client, s: Settings, environ, scrub: Scrubber) -> list[Finding]:
    out: list[Finding] = []
    add = lambda *a: out.append(Finding(*a))  # noqa: E731
    auth_fix = ("Sign in with `ant auth login` (Anthropic Console account with API billing, not a claude.ai plan), "
                "or put an API key from console.anthropic.com in ANTHROPIC_API_KEY with START_POC.cmd --setup-secrets.")
    try:
        info = client.models.retrieve(s.model_id)
    except Exception as e:  # noqa: BLE001
        kind = _err_kind(e)
        if kind == "auth":
            add("claude", "API authentication", BLOCKER, "the Anthropic API rejected the credentials", auth_fix)
        elif kind == "missing":
            add("claude", "API authentication", PASS, "credentials accepted")
            suggestion = ""
            try:
                ids = [m.id for m in client.models.list(limit=50)]
                listed = [i for i in ids if i.startswith("claude-opus")] or ids[:8]
                suggestion = (" Available here: " + ", ".join(listed)) if listed else ""
            except Exception:  # noqa: BLE001
                pass
            add("claude", "exact model ID", BLOCKER, f"{s.model_id} is not available to this account",
                f"Set DBXAUTO_MODEL_ID in .env to a model this account can use.{suggestion}")
        elif kind == "denied":
            add("claude", "API authentication", BLOCKER, "credentials accepted but this account may not use the API or this model",
                "In console.anthropic.com check the organization's API access, workspace and model permissions.")
        else:
            if type(e).__name__ in {"CredentialsError"} or "credential" in str(e).lower() or "api_key" in str(e).lower():
                add("claude", "API authentication", BLOCKER, "no Anthropic credentials were found on this machine", auth_fix)
            else:
                add("claude", "API authentication", BLOCKER, f"the model lookup failed: {scrub(e)}",
                    "Check the network or proxy, then run the preflight again.")
        return out
    add("claude", "API authentication", PASS, "credentials accepted (model lookup, not billed)")
    add("claude", "exact model ID", PASS if info.id == s.model_id else WARN, f"{info.id} ({getattr(info, 'display_name', '') or 'no display name'})",
        "" if info.id == s.model_id else f"The API resolved {s.model_id} to {info.id}; set DBXAUTO_MODEL_ID={info.id}.")
    max_out = getattr(info, "max_tokens", None)
    cap = s.caps.max_output_tokens_per_request
    if isinstance(max_out, int) and max_out < cap:
        add("claude", "output token cap", BLOCKER, f"the model allows {max_out} output tokens; the request cap is {cap}",
            "Lower max_output_tokens_per_request in config.py, or choose a model with a larger output limit.")
    else:
        add("claude", "output token cap", PASS, f"{cap} output tokens per request fits the model's limit")
    if getattr(info, "deprecated_at", None) or getattr(info, "retires_at", None):
        add("claude", "model lifecycle", WARN, "the model has a deprecation or retirement date", "Plan a move to its successor before that date.")
    add("claude", "billing balance", MANUAL, "credit balance and spend limits cannot be read without a billed call",
        "Check console.anthropic.com > Billing: enough credit for the configured per-run budget, and a spend limit at or above it.")
    return out


def check_budget(s: Settings) -> list[Finding]:
    """Offline: can the configured per-run budget cover a realistic run at the request cap? No dollar figures shown."""
    price = PRICES.get(s.model_id)
    if not price:
        return [Finding("budget", "per-run budget precheck", BLOCKER, f"{s.model_id} has no entry in the local price table",
                        "Add the model's prices to PRICES in config.py from the Anthropic pricing page, or use a listed model.")]
    cap, out_cap = s.caps.model_budget_usd, s.caps.max_output_tokens_per_request
    per_call = (Decimal(BASELINE_INPUT_TOKENS) * price["input"] + Decimal(out_cap) * price["output"]) / Decimal(1_000_000)
    fits = int(cap // per_call) if per_call else 0
    rounds = s.caps.repair_rounds_per_notebook
    baseline = 1 + 2 * 2 * (1 + rounds)  # planning + 2 objects x 2 notebooks x (first draft + repairs)
    status = PASS if fits >= baseline else BLOCKER
    out = [Finding("budget", "per-run budget precheck", status,
                   f"the configured per-run model budget covers {fits} worst-case requests "
                   f"({BASELINE_INPUT_TOKENS} input + {out_cap} output tokens each); a two-object run with {rounds} repair rounds needs about {baseline}",
                   "" if status == PASS else "Raise the per-run budget in config.py or lower max_output_tokens_per_request.")]
    out.append(Finding("budget", "price table", MANUAL, f"estimated prices from {PRICE_TABLE_VERSION}; the Anthropic bill is the authority",
                       "Re-check the model's prices on the Anthropic pricing page before the first paid run."))
    return out


# ------------------------------------------------------------------------------------------------ orchestration
def run_preflight(environ=None, *, settings: Settings | None = None, databricks=True, claude=True,
                  w_factory=workspace_client, claude_factory=anthropic_client) -> list[Finding]:
    env = os.environ if environ is None else environ
    s = settings or Settings()
    scrub = Scrubber(env)
    out: list[Finding] = []
    if databricks:
        missing = [k for k, v in (("DBX_HOST", s.host), ("DBX_ORCHESTRATOR_CLIENT_ID", env.get("DBX_ORCHESTRATOR_CLIENT_ID")),
                                  ("DBX_ORCHESTRATOR_CLIENT_SECRET", env.get("DBX_ORCHESTRATOR_CLIENT_SECRET") or env.get("DATABRICKS_CLIENT_SECRET")),
                                  ("DBX_DEVELOPMENT_APP_ID", env.get("DBX_DEVELOPMENT_APP_ID")), ("DBX_QA_APP_ID", env.get("DBX_QA_APP_ID")))
                   if is_placeholder(v)]
        if missing:
            out.append(Finding("databricks", "settings", BLOCKER, "not set in .env: " + ", ".join(missing),
                               "Fill them in .env; for the secret run START_POC.cmd --setup-secrets (input is hidden)."))
        else:
            try:
                w = w_factory(s, env)
            except ImportError:
                out.append(Finding("databricks", "Databricks SDK", BLOCKER, "databricks-sdk is not installed",
                                   "Run START_POC.cmd --preflight, which installs it, or: pip install -e .[live] -c constraints.txt"))
            except Exception as e:  # noqa: BLE001
                out.append(Finding("databricks", "client setup", BLOCKER, scrub(e), "Check DBX_HOST and the orchestrator credentials in .env."))
            else:
                out.extend(check_databricks(w, s, env, scrub))
    if claude:
        try:
            client = claude_factory()
        except ImportError:
            out.append(Finding("claude", "Anthropic SDK", BLOCKER, "anthropic is not installed", "Run START_POC.cmd once to install the backend packages."))
        except Exception as e:  # noqa: BLE001
            out.append(Finding("claude", "API authentication", BLOCKER, f"client setup failed: {scrub(e)}",
                               "Sign in with `ant auth login`, or set ANTHROPIC_API_KEY with START_POC.cmd --setup-secrets."))
        else:
            out.extend(check_claude(client, s, env, scrub))
    out.extend(check_budget(s))
    return out


def verdict(findings: list[Finding]) -> str:
    n = {k: sum(f.status == k for f in findings) for k in (PASS, WARN, BLOCKER, UNVERIFIED, MANUAL)}
    head = "NOT READY FOR LIVE RUNS" if n[BLOCKER] else ("READY, WITH ITEMS TO CONFIRM" if n[UNVERIFIED] or n[MANUAL] or n[WARN] else "READY")
    return head + " (" + ", ".join(f"{v} {k}" for k, v in n.items() if v) + ")"


def save_report(findings: list[Finding], data_dir: Path) -> Path:
    d = data_dir / "preflight"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"preflight-{time.strftime('%Y%m%d-%H%M%S')}.json"
    p.write_text(json.dumps({"verdict": verdict(findings), "findings": [asdict(f) for f in findings]}, indent=2))
    return p


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Read-only live-readiness preflight (Databricks and Anthropic). Never prints secrets.")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-databricks", action="store_true")
    ap.add_argument("--skip-claude", action="store_true")
    a = ap.parse_args(argv)
    from .envfile import bootstrap
    bootstrap(create=False, echo=(lambda line: None) if a.json else (lambda line: print(f"[config] {line}")))
    if not a.json:
        print("Preflight: read-only, non-billable checks. No job, cluster, schema, folder, grant or Claude message is created.")
    s = Settings()
    findings = run_preflight(settings=s, databricks=not a.skip_databricks, claude=not a.skip_claude)
    report = save_report(findings, s.data_dir)
    if a.json:
        print(json.dumps({"verdict": verdict(findings), "findings": [asdict(f) for f in findings], "report": str(report)}, indent=2))
    else:
        for f in findings:
            print(f"  {f.status:<10} {f.area:<13} {f.name}: {f.detail}")
            if f.fix and f.status != PASS:
                print(f"  {'':<10} {'':<13} FIX: {f.fix}")
        print(verdict(findings))
        print(f"Report saved to {report} (no secrets).")
    return 1 if any(f.status == BLOCKER for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
