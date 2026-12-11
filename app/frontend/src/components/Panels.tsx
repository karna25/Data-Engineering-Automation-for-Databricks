import { useState } from "react";
import { useApi } from "../api/context";
import type { AppConfig, Artifact, ModelCall, RunEvent, RunSummary } from "../types";
import { WORKFLOW_STEPS } from "../types";
import { workflowStatus } from "../workflow";
import { Card, Empty, Hash, Pill, Time } from "./ui";

export function WorkflowMonitor({ run, events, artifacts }: { run: RunSummary; events: RunEvent[]; artifacts: Artifact[] }) {
  const st = workflowStatus(run, events, artifacts);
  return (
    <Card title="Workflow">
      <ol className="workflow" aria-label="Workflow steps">
        {WORKFLOW_STEPS.map((s) => (
          <li key={s} className={`wf-${st[s]}`} aria-label={`${s}: ${st[s]}`}>
            <span className="dot" aria-hidden />
            {s}
          </li>
        ))}
      </ol>
    </Card>
  );
}

export function CostPanel({ calls, run, config }: { calls: ModelCall[]; run: RunSummary; config: AppConfig | null }) {
  const api = useApi();
  const spent = calls.reduce((s, c) => s + Number(c.estimated_cost), 0);
  const cap = Number(config?.caps.model_budget_usd ?? 0);
  return (
    <Card title="Cost and compute" actions={api.mode === "mock" ? <Pill tone="warn">sample figures</Pill> : run.synthetic ? <Pill tone="warn">fake workspace</Pill> : undefined}>
      <div className="grid-2">
        <section className="subcard" aria-label="Model ledger">
          <h3>Model spend</h3>
          <p className="big">${spent.toFixed(4)} <span className="muted">estimated</span></p>
          <div className="meter" role="meter" aria-valuemin={0} aria-valuemax={cap} aria-valuenow={spent}><span style={{ width: `${cap > 0 ? Math.min(100, (spent / cap) * 100) : 0}%` }} /></div>
          {calls.length === 0 ? <Empty>No model calls.</Empty> : (
            <table className="table compact">
              <thead><tr><th>Purpose</th><th>In</th><th>Out</th><th>Cost</th><th>Worst case</th></tr></thead>
              <tbody>
                {calls.map((c) => <tr key={c.id}><td>{c.purpose}</td><td>{c.input_tokens}</td><td>{c.output_tokens}</td><td>${c.estimated_cost}</td><td>${c.worst_case_cost}</td></tr>)}
              </tbody>
            </table>
          )}
        </section>
        <section className="subcard" aria-label="Databricks compute">
          <h3>Databricks compute</h3>
          <p className="big">{run.jobs.used} <span className="muted">of {run.jobs.cap} job submissions</span></p>
          <ul className="plain">
            <li>Timeout per job: {config?.caps.job_timeout_minutes ?? "?"} min; per run: {config?.caps.run_elapsed_minutes ?? "?"} min</li>
            <li>Development runs as <code>{config?.identities.development}</code></li>
            <li>QA runs as <code>{config?.identities.qa}</code> (read-only)</li>
          </ul>
        </section>
      </div>
    </Card>
  );
}

export function ArtifactsPanel({ artifacts }: { artifacts: Artifact[] }) {
  const api = useApi();
  const [preview, setPreview] = useState<{ id: string; text: string } | null>(null);
  async function show(a: Artifact) {
    setPreview({ id: a.artifact_id, text: await api.artifactText(a.artifact_id).catch((e) => String(e)) });
  }
  const visible = artifacts.filter((a) => a.artifact_type !== "upload");
  return (
    <Card title="Artifacts" actions={<span className="muted">{visible.length}</span>}>
      {visible.length === 0 ? <Empty>No artifacts yet.</Empty> : (
        <table className="table compact">
          <thead><tr><th>Artifact</th><th>Type</th><th>Object</th><th>By</th><th>Hash</th><th>Created</th><th /></tr></thead>
          <tbody>
            {visible.map((a) => (
              <tr key={a.artifact_id}>
                <td><code>{a.artifact_id}</code></td><td>{a.artifact_type}</td><td>{a.object_id ?? ""}</td><td>{a.produced_by}</td>
                <td><Hash value={a.sha256} n={8} /></td><td><Time at={a.created_at} /></td>
                <td>
                  <button className="link" onClick={() => show(a)}>Preview</button>{" "}
                  <a href={api.artifactUrl(a.artifact_id)} download={a.artifact_id.replace(/[:/]/g, "_")}>Download</a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {preview && (
        <div className="preview">
          <div className="row"><strong>{preview.id}</strong><button className="link" onClick={() => setPreview(null)}>Close preview</button></div>
          <pre className="code">{preview.text}</pre>
        </div>
      )}
    </Card>
  );
}
