import { useEffect, useState } from "react";
import { useApi } from "../api/context";
import { ApprovalPanel, IntakePanel, ScopeChangePanel } from "../components/ApprovalPanel";
import { ClarificationPanel, HumanDecisionPanel } from "../components/Decisions";
import { EventLog } from "../components/EventLog";
import { ObjectCard } from "../components/ObjectCard";
import { ObjectDetail } from "../components/ObjectDetail";
import { ArtifactsPanel, CostPanel, WorkflowMonitor } from "../components/Panels";
import { Card, ErrorNote, Pill, StatePill, Time } from "../components/ui";
import { useRun } from "../hooks";
import { runTone } from "../status";
import { AdapterStatusCard, AgentPhasePanel, HistoryPanel, StartPanel, useAdapterStatus } from "../components/StartPanel";
import type { AppConfig, CancelResult, IntakeReport, ScopeChange } from "../types";
import { TERMINAL_RUN } from "../types";

function CancelControl({ runId, status, onDone, result, setResult }: {
  runId: string; status: string; onDone: () => void; result: CancelResult | null; setResult: (r: CancelResult) => void;
}) {
  const api = useApi();
  const [error, setError] = useState<string | null>(null);
  if (status === "intake_complete") return null;
  if (TERMINAL_RUN.includes(status as never)) {
    return result?.databricks_cancel && status === "cancelled" ? <p className="muted cancel-note">{result.databricks_cancel}</p> : null;
  }
  async function run(fn: () => Promise<CancelResult>) {
    setError(null);
    try {
      setResult(await fn());
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <div className="cancel">
      {status === "cancellation_pending" ? (
        <>
          <Pill tone="active">Cancellation pending: waiting for Databricks to confirm {result?.unconfirmed.length || "active"} job(s)</Pill>
          {api.mode === "http" && <button onClick={() => run(() => api.confirmCancel(runId))}>Check again</button>}
        </>
      ) : (
        <button className="danger" onClick={() => run(() => api.cancel(runId))}>Cancel run</button>
      )}
      {result?.databricks_cancel && <p className="muted cancel-note">{result.databricks_cancel}</p>}
      <ErrorNote message={error} />
    </div>
  );
}

export function RunPage({ runId, objectId }: { runId: string; objectId?: string }) {
  const api = useApi();
  const data = useRun(runId);
  const [intake, setIntake] = useState<IntakeReport | null>(null);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const { run, events, jobs, evidence, artifacts, calls, error, refresh, connection } = data;
  const adapter = useAdapterStatus();
  // Kept here, not in CancelControl, so the cancel note survives a re-render of the header.
  const [cancelResult, setCancelResult] = useState<CancelResult | null>(null);

  useEffect(() => {
    api.getIntake(runId).then(setIntake, () => setIntake(null));
    api.config().then(setConfig, () => setConfig(null));
  }, [api, runId, run?.scope, run?.n_objects]);

  // A failed refresh after the run has loaded shows a note but keeps the page; only a first load failure replaces it.
  if (error && !run) return <ErrorNote message={error} />;
  if (!run || !intake) return <p className="muted">Loading run…</p>;

  const reload = () => {
    void refresh();
    api.getIntake(runId).then(setIntake, () => undefined);
  };
  const scopeEvent = [...events].reverse().find((e) => e.kind === "scope_change");
  const lastApproval = [...events].reverse().find((e) => e.kind === "approved");
  const scopePending = run.status === "awaiting_approval" && scopeEvent && (!lastApproval || lastApproval.seq < scopeEvent.seq);
  const selected = objectId ? run.objects.find((o) => o.object_id === objectId) : undefined;
  const repairBound = Number(config?.caps.repair_rounds_per_notebook ?? 2);
  const grains = Object.fromEntries(intake.objects.map((o) => [o.object_id, o.grain]));

  return (
    <div className="stack">
      {error && <ErrorNote message={`Could not refresh the run: ${error}`} />}
      <Card>
        <div className="run-head">
          <div>
            <h1>Run <code>{run.run_id}</code></h1>
            <p className="muted">Created <Time at={run.created_at} /> · {run.instruction}</p>
          </div>
          <div className="run-status">
            <StatePill state={run.status} tone={runTone(run.status)} />
            {connection === "reconnecting" && <Pill tone="wait">event stream reconnecting</Pill>}
            {run.stop_reason && <span className="muted">{run.stop_reason}</span>}
            <CancelControl runId={run.run_id} status={run.status} onDone={reload} result={cancelResult} setResult={setCancelResult} />
          </div>
        </div>
      </Card>
      <WorkflowMonitor run={run} events={events} artifacts={artifacts} />
      {(run.status === "intake_complete" || (run.status === "awaiting_approval" && !scopePending)) && (
        <>
          <IntakePanel intake={intake} scope={run.scope} />
          <ApprovalPanel run={run} intake={intake} onDone={reload} />
        </>
      )}
      {run.status === "approved" && api.mode === "http" && <StartPanel run={run} adapter={adapter} onDone={reload} />}
      {run.status === "awaiting_agent_phase" && <AgentPhasePanel run={run} events={events} adapter={adapter} onDone={reload} />}
      {scopePending && <ScopeChangePanel run={run} change={scopeEvent.payload as unknown as ScopeChange} onDone={reload} />}
      {run.objects.filter((o) => o.state === "awaiting_clarification").map((o) => (
        <ClarificationPanel key={o.object_id} runId={run.run_id} obj={o} onDone={reload} />
      ))}
      {run.objects.filter((o) => o.state === "awaiting_human_decision").map((o) => (
        <HumanDecisionPanel key={o.object_id} runId={run.run_id} obj={o} evidence={evidence} onDone={reload} />
      ))}
      {run.objects.length > 0 && (
        <Card title={`Objects (${run.objects.length} approved, ${run.objects.length * 2} notebooks)`}>
          {run.status === "partial_success" && <p className="warning">Partial success: at least one object passed QA and at least one did not. Each object's result stands on its own.</p>}
          <div className="objects">
            {run.objects.map((o) => (
              <ObjectCard key={o.object_id} runId={run.run_id} obj={o} grain={grains[o.object_id]} artifacts={artifacts} jobs={jobs} repairBound={repairBound} />
            ))}
          </div>
          <p className="muted">Signoff overall: {run.signoff_summary}. Technical status and signoff are separate.</p>
        </Card>
      )}
      {selected && <ObjectDetail runId={run.run_id} obj={selected} artifacts={artifacts} jobs={jobs} evidence={evidence} events={events} onChange={reload} />}
      {run.approval && <CostPanel calls={calls} run={run} config={config} />}
      {api.mode === "http" && <AdapterStatusCard status={adapter} />}
      <EventLog events={events} />
      <ArtifactsPanel artifacts={artifacts} />
      {api.mode === "http" && <HistoryPanel runId={run.run_id} tick={events.length} />}
    </div>
  );
}
