import { useEffect, useState } from "react";
import { useApi } from "../api/context";
import { href } from "../router";
import { runTone } from "../status";
import type { RunSummary } from "../types";
import { StatePill } from "./ui";

export function Sidebar({ activeRun, tick }: { activeRun?: string; tick: number }) {
  const api = useApi();
  const [runs, setRuns] = useState<RunSummary[]>([]);
  useEffect(() => {
    api.listRuns().then(setRuns, () => setRuns([]));
    const t = setInterval(() => api.listRuns().then(setRuns, () => undefined), 2000);
    return () => clearInterval(t);
  }, [api, tick]);
  return (
    <nav className="sidebar" aria-label="Run history">
      <a className="new" href={href({ page: "runs" })}>+ New run</a>
      <h2>Run history</h2>
      {runs.length === 0 && <p className="muted">No runs yet.</p>}
      <ul>
        {runs.map((r) => (
          <li key={r.run_id} className={r.run_id === activeRun ? "active" : ""}>
            <a href={href({ page: "run", runId: r.run_id })}>
              <code>{r.run_id}</code>
              <StatePill state={r.status} tone={runTone(r.status)} />
              <span className="muted">{new Date(r.created_at).toLocaleString()}</span>
            </a>
          </li>
        ))}
      </ul>
    </nav>
  );
}
