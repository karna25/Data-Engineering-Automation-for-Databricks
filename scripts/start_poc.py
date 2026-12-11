"""Start the Data Engineering Automation for Databricks locally: backend (FastAPI) and frontend (Vite), in one step.

START_POC.cmd runs this script. It can also be run directly:  python scripts/start_poc.py [options]

What it does, in order:
  1. Creates .env from .env.example only if .env does not exist (never overwrites), then loads it.
  2. Uses .venv (creating it and installing the backend if needed) and app/frontend/node_modules (npm install if needed).
  3. Asks for missing secrets without echoing them, only when a switched-on feature needs them or --setup-secrets is
     given, and writes them to .env only where the value is empty or a placeholder.
  4. Prints the offline readiness check.
  5. Checks the ports. A backend or frontend of this POC already running is restarted (only that process, identified
     by its own health answer or page). An unrelated application on a port is never touched: the next free port is used.
  6. Starts both, waits until they answer, prints the URLs and opens the browser. Ctrl+C stops both.

Secret values are never printed or logged. Live Databricks and paid Claude calls stay off unless switched on in .env.
Standard library only, so it runs before the virtual environment exists. Messages are ASCII for the Windows console.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO / "app" / "backend"
FRONTEND_DIR = REPO / "app" / "frontend"
STATE_DIR = REPO / "local_runs" / ".poc"
IS_WINDOWS = os.name == "nt"
APP_MARKER = "databricks-automation"
PAGE_TITLE = "<title>Data Engineering Automation for Databricks</title>"
BACKEND_MODULES = ("fastapi", "uvicorn", "multipart", "langgraph", "anthropic", "openpyxl")

sys.path.insert(0, str(BACKEND_DIR))
from dbxauto import envfile  # noqa: E402  (standard library only)


class StartError(RuntimeError):
    pass


def say(msg: str = "") -> None:
    print(f"[start] {msg}" if msg else "", flush=True)


# ---------------------------------------------------------------------------------------------------- ports and identity
def port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def http_get(url: str, timeout: float = 2.0) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "start-poc"})
    # Local addresses only: bypass any proxy configured for the machine.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except (urllib.error.URLError, OSError, ValueError):
        return 0, ""


def is_our_backend(port: int) -> bool:
    status, body = http_get(f"http://127.0.0.1:{port}/api/health")
    if status != 200:
        return False
    try:
        return json.loads(body).get("app") == APP_MARKER
    except (ValueError, AttributeError):
        return False


def is_our_frontend(port: int) -> bool:
    status, body = http_get(f"http://127.0.0.1:{port}/")
    return status == 200 and PAGE_TITLE in body


def parse_netstat_listeners(text: str, port: int) -> set[int]:
    """PIDs listening on a TCP port, from `netstat -ano` output (Windows)."""
    pids: set[int] = set()
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[0].upper() == "TCP" and parts[3].upper() == "LISTENING":
            if re.search(rf"[:.]{port}$", parts[1]):
                try:
                    pids.add(int(parts[4]))
                except ValueError:
                    pass
    return pids


def listener_pids(port: int) -> set[int]:
    """Best effort: the processes listening on a local port. Empty when the platform tool is unavailable."""
    try:
        if IS_WINDOWS:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=15).stdout
            return parse_netstat_listeners(out, port)
        if shutil.which("lsof"):
            out = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"], capture_output=True, text=True, timeout=15).stdout
            return {int(x) for x in out.split() if x.isdigit()}
    except (OSError, subprocess.SubprocessError):
        pass
    return set()


def stop_pid(pid: int) -> None:
    """Stop one process (and its children on Windows). Only ever called for a process identified as this POC's."""
    if pid <= 0 or pid == os.getpid():
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30)
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass


def wait_port_free(port: int, seconds: float = 15) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if not port_in_use(port):
            return True
        time.sleep(0.3)
    return not port_in_use(port)


def free_port_from(port: int, tries: int = 20) -> int:
    for p in range(port, port + tries):
        if not port_in_use(p):
            return p
    raise StartError(f"no free port between {port} and {port + tries - 1}")


def claim_port(role: str, port: int, identify) -> int:
    """Make `port` usable for `role`. Restart our own process if it holds the port; never touch anything else."""
    if not port_in_use(port):
        return port
    if identify(port):
        pids = listener_pids(port)
        if pids:
            say(f"The POC {role} is already running on port {port}; restarting it so it picks up the current code and .env.")
            for pid in pids:
                stop_pid(pid)
            if wait_port_free(port):
                return port
        say(f"The POC {role} on port {port} could not be stopped automatically; leaving it running.")
    else:
        say(f"Port {port} is used by another application (not this POC). It is left alone.")
    new = free_port_from(port + 1)
    say(f"Using port {new} for the {role} instead.")
    return new


# ---------------------------------------------------------------------------------------------------- environment setup
def venv_python() -> Path:
    return REPO / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")


def has_modules(python: str, modules: tuple[str, ...] = BACKEND_MODULES) -> bool:
    code = "import importlib.util,sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in %r) else 1)" % (modules,)
    return subprocess.run([python, "-c", code], cwd=REPO, capture_output=True).returncode == 0


def run_step(cmd: list[str], cwd: Path, what: str) -> None:
    say(what)
    rc = subprocess.run(cmd, cwd=cwd).returncode
    if rc != 0:
        raise StartError(f"{what} failed (exit code {rc}). The command was: {' '.join(cmd)}")


def ensure_python(skip_install: bool) -> str:
    vpy = venv_python()
    if vpy.exists():
        python = str(vpy)
    elif has_modules(sys.executable):
        say(f"No .venv found; using the Python that started this script ({sys.executable}), which has the backend installed.")
        return sys.executable
    else:
        if skip_install:
            raise StartError("no .venv and the backend is not installed; run START_POC.cmd without --skip-install")
        run_step([sys.executable, "-m", "venv", str(REPO / ".venv")], REPO, "Creating the virtual environment .venv")
        python = str(vpy)
    if has_modules(python):
        return python
    if skip_install:
        raise StartError("backend packages are missing from .venv; run START_POC.cmd without --skip-install")
    install = ["install", "-e", ".[dev]", "-c", "constraints.txt"]
    if subprocess.run([python, "-m", "pip", "--version"], capture_output=True).returncode != 0:
        if shutil.which("uv"):
            run_step(["uv", "pip", "install", "--python", python, *install[1:]], REPO, "Installing backend packages (uv)")
            return python
        run_step([python, "-m", "ensurepip", "--upgrade"], REPO, "Adding pip to .venv")
    run_step([python, "-m", "pip", *install], REPO, "Installing backend packages (first run only)")
    if not has_modules(python):
        raise StartError("backend packages are still missing after installation; see the pip output above")
    return python


def ensure_live_sdk(python: str, skip_install: bool) -> None:
    """The preflight needs the pinned Databricks SDK (the `live` extra). Installed on first use only."""
    if has_modules(python, ("databricks.sdk",)):
        return
    if skip_install:
        raise StartError("databricks-sdk is missing; run START_POC.cmd --preflight without --skip-install")
    if subprocess.run([python, "-m", "pip", "--version"], capture_output=True).returncode != 0 and shutil.which("uv"):
        run_step(["uv", "pip", "install", "--python", python, "-e", ".[dev,live]", "-c", "constraints.txt"], REPO, "Installing the Databricks SDK (uv)")
    else:
        run_step([python, "-m", "pip", "install", "-e", ".[dev,live]", "-c", "constraints.txt"], REPO, "Installing the Databricks SDK (first preflight only)")


def ensure_frontend(skip_install: bool) -> str:
    node = shutil.which("node")
    if not node:
        raise StartError("Node.js was not found on PATH. Install Node.js LTS from https://nodejs.org/ and run START_POC.cmd again.")
    if not (FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js").exists():
        if skip_install:
            raise StartError("frontend packages are missing; run START_POC.cmd without --skip-install")
        npm = shutil.which("npm")
        if not npm:
            raise StartError("npm was not found on PATH; reinstall Node.js LTS from https://nodejs.org/")
        run_step([npm, "install", "--no-audit", "--no-fund"], FRONTEND_DIR, "Installing frontend packages (first run only)")
    return node


def prompt_secrets(force: bool) -> None:
    """Ask for missing secrets without echoing; write them to .env only where the value is empty or a placeholder."""
    wanted = []
    if force or envfile.switch_on("DBX_LIVE_ENABLED"):
        wanted.append(("DBX_ORCHESTRATOR_CLIENT_SECRET", "Databricks orchestrator OAuth secret"))
    if force or envfile.switch_on("DBXAUTO_PAID_CALLS"):
        wanted.append(("ANTHROPIC_API_KEY", "Anthropic API key (leave empty if you use `ant auth login`)"))
    for key, label in wanted:
        if not envfile.is_placeholder(os.environ.get(key)):
            say(f"{key} is already set in .env; not asking.")
            continue
        if not sys.stdin or not sys.stdin.isatty():
            say(f"{key} is not set and there is no console to ask for it; the feature that needs it will refuse to run.")
            continue
        value = getpass.getpass(f"[start] {label} (input hidden, Enter to skip): ").strip()
        if not value:
            say(f"Skipped {key}.")
            continue
        envfile.set_env_value(key, value)
        os.environ[key] = value
        say(f"Saved {key} to .env (value not shown).")


# ---------------------------------------------------------------------------------------------------- process control
def write_pid(role: str, pid: int, port: int) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    (STATE_DIR / f"{role}.json").write_text(json.dumps({"pid": pid, "port": port, "started": time.time()}))


def clear_pid(role: str) -> None:
    try:
        (STATE_DIR / f"{role}.json").unlink()
    except FileNotFoundError:
        pass


def wait_until(check, proc: subprocess.Popen, seconds: float, what: str) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise StartError(f"the {what} exited during startup (exit code {proc.returncode}); see its messages above")
        if check():
            return
        time.sleep(0.5)
    raise StartError(f"the {what} did not answer within {int(seconds)} seconds")


def stop_children(children: list[tuple[str, subprocess.Popen]]) -> None:
    for role, proc in children:
        if proc.poll() is None:
            say(f"Stopping the {role}.")
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=30)
            else:
                proc.terminate()
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    proc.kill()
        clear_pid(role)


def start(args: argparse.Namespace) -> int:
    say(f"Project folder: {REPO}")
    if envfile.ensure_env_file():
        say("Created .env from .env.example. Your existing settings were not touched (there was no .env).")
    load = envfile.load_env_file()
    for line in envfile.describe(load):
        say(line)

    python = ensure_python(args.skip_install)
    if args.preflight:
        prompt_secrets(args.setup_secrets)
        ensure_live_sdk(python, args.skip_install)
        env = dict(os.environ)
        env["PYTHONPATH"] = str(BACKEND_DIR) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONIOENCODING"] = "utf-8"
        say("Running the live-readiness preflight (read-only; no jobs, no paid Claude calls).")
        return subprocess.run([python, "-m", "dbxauto.preflight"], cwd=REPO, env=env).returncode
    node = ensure_frontend(args.skip_install)
    prompt_secrets(args.setup_secrets)
    for key in envfile.missing_for_enabled_features():
        say(f"WARNING: a switched-on feature needs {key}, which is not set. That feature will refuse to run.")

    child_env = dict(os.environ)
    child_env["PYTHONPATH"] = str(BACKEND_DIR) + (os.pathsep + child_env["PYTHONPATH"] if child_env.get("PYTHONPATH") else "")
    child_env["PYTHONIOENCODING"] = "utf-8"

    say("Readiness check (offline; nothing is contacted):")
    subprocess.run([python, "-m", "dbxauto.readiness"], cwd=REPO, env=child_env)
    if args.check:
        return 0

    bport = claim_port("backend", int(os.environ.get("DBXAUTO_BACKEND_PORT", "8000") or 8000), is_our_backend)
    fport = claim_port("frontend", int(os.environ.get("DBXAUTO_FRONTEND_PORT", "5173") or 5173), is_our_frontend)
    backend_url, frontend_url = f"http://127.0.0.1:{bport}", f"http://127.0.0.1:{fport}"
    child_env["DBXAUTO_BACKEND_PORT"], child_env["DBXAUTO_FRONTEND_PORT"] = str(bport), str(fport)
    child_env["DBXAUTO_BACKEND_URL"] = backend_url

    children: list[tuple[str, subprocess.Popen]] = []
    try:
        say(f"Starting the backend on {backend_url}")
        backend = subprocess.Popen([python, "-m", "uvicorn", "dbxauto.api:serve_app", "--factory",
                                    "--host", "127.0.0.1", "--port", str(bport)], cwd=REPO, env=child_env)
        children.append(("backend", backend))
        write_pid("backend", backend.pid, bport)
        wait_until(lambda: is_our_backend(bport), backend, 90, "backend")

        if envfile.switch_on("DBX_LIVE_ENABLED"):
            # Live jobs are observed by a separate watcher process that only records job states.
            say("Live Databricks is switched on: starting the job watcher (records job states only).")
            watcher = subprocess.Popen([python, "-m", "dbxauto.watcher"], cwd=REPO, env=child_env)
            children.append(("watcher", watcher))
            write_pid("watcher", watcher.pid, 0)

        say(f"Starting the frontend on {frontend_url}")
        frontend = subprocess.Popen([node, str(FRONTEND_DIR / "node_modules" / "vite" / "bin" / "vite.js"),
                                     "--host", "127.0.0.1", "--port", str(fport), "--strictPort"], cwd=FRONTEND_DIR, env=child_env)
        children.append(("frontend", frontend))
        write_pid("frontend", frontend.pid, fport)
        wait_until(lambda: is_our_frontend(fport), frontend, 90, "frontend")

        say("")
        say("Data Engineering Automation for Databricks is running:")
        say(f"  App (open this):  {frontend_url}/")
        say(f"  Backend API:      {backend_url}/api/health")
        say(f"  API docs:         {backend_url}/docs")
        if envfile.switch_on("DBX_LIVE_ENABLED") or envfile.switch_on("DBXAUTO_PAID_CALLS"):
            say("Live mode is switched on in .env. Nothing live happens until you approve a specific run with the live authorization.")
        else:
            say("Live Databricks and paid Claude calls stay off unless switched on in .env.")
        say("Press Ctrl+C in this window to stop both.")
        if not args.no_browser:
            webbrowser.open(f"{frontend_url}/")
        while all(p.poll() is None for _, p in children):
            time.sleep(1)
        for role, p in children:
            if p.poll() is not None:
                say(f"The {role} stopped (exit code {p.returncode}); stopping the rest.")
        return 1
    except KeyboardInterrupt:
        say("Ctrl+C received.")
        return 0
    finally:
        stop_children(children)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Start Data Engineering Automation for Databricks locally (backend and frontend).")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser")
    ap.add_argument("--setup-secrets", action="store_true", help="ask for missing secrets (input hidden) and save them to .env")
    ap.add_argument("--check", action="store_true", help="set up and run the readiness check, then exit without starting")
    ap.add_argument("--preflight", action="store_true",
                    help="run the read-only live-readiness preflight against Databricks and Anthropic, then exit")
    ap.add_argument("--skip-install", action="store_true", help="never install packages; fail if any are missing")
    args = ap.parse_args(argv)
    try:
        return start(args)
    except StartError as e:
        say(f"ERROR: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
