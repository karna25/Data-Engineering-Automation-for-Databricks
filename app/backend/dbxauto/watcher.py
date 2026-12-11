"""Job watcher: observes Databricks jobs and records what it sees. Nothing else.

It writes only job observations (the observation columns of `jobs`, `job_observations` rows and `job_state` events).
It never changes object or run state and never verifies evidence: the harness applies a terminal result when it
resumes the waiting graph node. With the fake workspace the harness calls `poll_once` inline; against live Databricks
it runs as its own process (`python -m dbxauto.watcher`), which stays inert until live access is authorized.
"""
from __future__ import annotations

import argparse
import sys
import time

from .runs import RunManager


class Watcher:
    def __init__(self, manager: RunManager, observer: str = "watcher") -> None:
        self.m = manager
        self.observer = observer

    def active_jobs(self, run_id: str | None = None) -> list[dict]:
        if run_id:
            return self.m.jobs.active(run_id)
        return self.m.ledger.all("SELECT * FROM jobs WHERE state != 'TERMINATED' AND databricks_run_id IS NOT NULL")

    def poll_once(self, run_id: str | None = None) -> int:
        """Poll every active job once. Returns how many jobs reached a terminal state in this pass."""
        finished = 0
        for job in self.active_jobs(run_id):
            try:
                row = self.m.jobs.poll(job["submission_id"], observer=self.observer)
            except KeyError:
                continue  # the adapter no longer knows the job; startup reconciliation records it as lost
            finished += row["state"] == "TERMINATED"
        return finished

    def run_forever(self, busy_interval: float = 10.0, idle_interval: float = 30.0) -> None:  # pragma: no cover - live only
        while True:
            busy = bool(self.active_jobs())
            self.poll_once()
            time.sleep(busy_interval if busy else idle_interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Observe Databricks jobs for the local run ledger.")
    parser.parse_args(argv)
    from .envfile import bootstrap
    bootstrap(create=False, echo=lambda line: print(f"[config] {line}", file=sys.stderr))
    from .config import Settings
    from .databricks.client import LiveDisabled
    from .databricks.live import LiveDatabricks
    settings = Settings()
    try:
        client = LiveDatabricks(settings)
    except LiveDisabled as e:
        print(f"BLOCKED_LIVE: {e}. With the fake workspace the backend observes jobs itself.", file=sys.stderr)
        return 2
    Watcher(RunManager(settings, client)).run_forever()  # pragma: no cover - live only
    return 0  # pragma: no cover


if __name__ == "__main__":
    sys.exit(main())
