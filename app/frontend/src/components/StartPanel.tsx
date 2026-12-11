import { useEffect, useState } from "react";
import { useApi } from "../api/context";
import { label, type Tone } from "../status";
import type { AdapterLevel, AdapterStatus, RunEvent, RunHistory, RunSummary, StartStep } from "../types";
import { Card, Empty, ErrorNote, Pill, Time } from "./ui";

const LEVEL_TONE: Record<AdapterLevel, Tone> = { MOCK: "warn", NOT_CONFIGURED: "neutral", UNVERIFIED: "wait", VERIFIED: "good" };

export function useAdapterStatus(): AdapterStatus | null {
  const api = useApi();
  const [status, setStatus] = useState<AdapterStatus | null>(null);
  useEffect(() => {
    api.adapterStatus().then(setStatus, () => setStatus(null));
  }, [api]);
  return status;
}

/** What the backend can reach. Nothing here is a live check; each level says how far it has been verified. */
export function AdapterStatusCard({ status }: { status: AdapterStatus | null }) {
  if (!status) return null;
  const d = status.databricks;
  return (
    <Card title="Connections" actions={<span className="muted">read from configuration; nothing was created</span>}>
      <dl className="facts" aria-label="Adapter status">
        <dt>Databricks</dt>
        <dd><Pill tone={LEVEL_TONE[d.status]}>{d.status}</Pill> {d.detail}</dd>
        <dt>Claude</dt>
        <dd><Pill tone={LEVEL_TONE[status.model.status]}>{status.model.status}</Pill> {status.model.detail}</dd>
        <dt>Identities</dt>
        <dd>{Object.entries(d.identities).map(([role, i]) => <span key={role} className="ident">{role} <code>{i.id}</code> <Pill tone="wait">{i.status}</Pill></span>)}</dd>
        <dt>Privileges</dt><dd><Pill tone="wait">{d.privileges}</Pill></dd>
        <dt>Compute</dt><dd><code>{d.compute_profile}</code> <Pill tone="wait">proposed</Pill></dd>
      </dl>
    </Card>
  );
}

function stepTone(s: StartStep): Tone {
  if (s.status === "failed") return "bad";
  if (s.status === "ok") return "good";
  if (s.status === "MOCK") return "warn";
  return "neutral";
}

const STEP_LABEL: Record<string, string> = {
  intake: "Re-run the free intake check", adapter_check: "Read adapter configuration", provisioning: "Create per-run schemas", bronze: "Load raw sources into Bronze",
};

export function startSteps(events: RunEvent[]): StartStep[] {
  return events.filter((e) => e.kind === "start_step").map((e) => e.payload as unknown as StartStep);
}

export function StepList({ steps }: { steps: StartStep[] }) {
  if (!steps.length) return <Empty>No step has run yet.</Empty>;
  return (
    <ol className="start-steps" aria-label="Safe start steps">
      {steps.map((s, i) => (
        <li key={i}>
          <strong>{STEP_LABEL[s.step] ?? s.step}</strong> <Pill tone={stepTone(s)}>{s.status}</Pill>{" "}
          {s.provenance === "mock" && <Pill tone="warn" title="Done in the backend's fake workspace">fake workspace</Pill>}
          <div className="muted">{s.detail}</div>
        </li>
      ))}
    </ol>
  );
}

/** Shown once a run is approved: the safe, non-AI steps that need no model. */
export function StartPanel({ run, adapter, onDone }: { run: RunSummary; adapter: AdapterStatus | null; onDone: () => void }) {
  const api = useApi();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = adapter?.databricks.adapter === "live";

  async function start() {
    setBusy(true);
    setError(null);
    try {
      await api.start(run.run_id);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      onDone();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Start the approved run" className="approval">
      <p>Starting runs only deterministic steps. No model is called, and no notebook or job is created.</p>
      <ol className="plain numbered">
        <li>Re-run the free intake check and confirm the files still match what you approved.</li>
        <li>Read the Databricks and Claude configuration. This creates nothing.</li>
        <li>
          {live
            ? "Skip provisioning and Bronze: real Databricks work needs a separate approval that this version does not ask for."
            : "Create the per-run schemas and load the raw sources into Bronze in the fake workspace (labelled MOCK)."}
        </li>
      </ol>
      <p className="muted">The run then waits for the agent workflow, which adds planning, notebook generation and jobs.</p>
      <ErrorNote message={error} />
      <button className="primary" onClick={start} disabled={busy}>{busy ? "Running safe checks…" : "Run safe checks"}</button>
    </Card>
  );
}

/** Lets a person exercise the clarification and scope-change screens before Claude can raise them. */
function TestEvents({ run, onDone }: { run: RunSummary; onDone: () => void }) {
  const api = useApi();
  const [objectId, setObjectId] = useState(run.objects.find((o) => o.state !== "skipped")?.object_id ?? "");
  const [question, setQuestion] = useState("Which date should age be calculated from?");
  const [ids, setIds] = useState(run.objects.map((o) => o.object_id).slice(0, 1).join(", "));
  const [error, setError] = useState<string | null>(null);

  async function send(kind: "clarification" | "scope_change") {
    setError(null);
    try {
      if (kind === "clarification") await api.testEvent(run.run_id, { kind, object_id: objectId, question });
      else await api.testEvent(run.run_id, { kind, object_ids: ids.split(/[\s,]+/).filter(Boolean) });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <details className="test-events">
      <summary><Pill tone="wait">TEST EVENT</Pill> Try the clarification and scope-change screens</summary>
      <p className="muted">These events are labelled as tests in the timeline. They stand in for questions Claude raises during the agent workflow.</p>
      <div className="row">
        <select aria-label="Test object" value={objectId} onChange={(e) => setObjectId(e.target.value)}>
          {run.objects.map((o) => <option key={o.object_id} value={o.object_id}>{o.object_id}</option>)}
        </select>
        <input aria-label="Test question" value={question} onChange={(e) => setQuestion(e.target.value)} />
        <button onClick={() => send("clarification")} disabled={!question.trim()}>Ask a test clarification</button>
      </div>
      <div className="row">
        <input aria-label="Test object list" value={ids} onChange={(e) => setIds(e.target.value)} />
        <button onClick={() => send("scope_change")} disabled={!ids.trim()}>Send a test scope change</button>
      </div>
      <ErrorNote message={error} />
    </details>
  );
}

export function AgentPhasePanel({ run, events, adapter, onDone }: { run: RunSummary; events: RunEvent[]; adapter: AdapterStatus | null; onDone: () => void }) {
  return (
    <Card title="Waiting for the agent workflow" actions={<Pill tone="wait">{label(run.status)}</Pill>}>
      <p>
        The safe checks are done. Planning, notebook generation, Development and QA jobs run only when the agent workflow is switched on (<code>DBXAUTO_AGENT_PHASE</code>), so <strong>no Development, QA
        or job step has started</strong> and no model has been called.
      </p>
      <StepList steps={startSteps(events)} />
      {adapter?.test_events && <TestEvents run={run} onDone={onDone} />}
    </Card>
  );
}

export function HistoryPanel({ runId, tick }: { runId: string; tick: number }) {
  const api = useApi();
  const [h, setH] = useState<RunHistory | null>(null);
  useEffect(() => {
    api.history(runId).then(setH, () => setH(null));
  }, [api, runId, tick]);
  if (!h) return null;
  return (
    <Card title="History" actions={<span className="muted">from the backend ledger</span>}>
      <h3>Approvals</h3>
      {h.approvals.length === 0 ? <Empty>Not approved yet.</Empty> : (
        <table className="table compact" aria-label="Approvals">
          <thead><tr><th>Version</th><th>Kind</th><th>By</th><th>At</th><th>Objects</th><th>Expires</th></tr></thead>
          <tbody>
            {h.approvals.map((a) => (
              <tr key={a.version}><td>{a.version}</td><td>{a.kind}</td><td>{a.approved_by}</td><td><Time at={a.at} /></td><td>{a.envelope.object_ids.join(", ")}</td><td><Time at={a.envelope.expires_at} full /></td></tr>
            ))}
          </tbody>
        </table>
      )}
      {h.human_decisions.length > 0 && (
        <>
          <h3>Decisions on QA failures</h3>
          <ul className="plain">{h.human_decisions.map((d, i) => <li key={i}><Time at={d.at} /> {d.object_id}: {label(d.decision)} by {d.by}{d.notes ? `: ${d.notes}` : ""}</li>)}</ul>
        </>
      )}
      <h3>Run status changes</h3>
      <ul className="plain">{h.run_transitions.map((t, i) => <li key={i}><Time at={t.at} /> {label(t.from_status ?? "created")} to {label(t.to_status)}{t.reason ? `: ${t.reason}` : ""}</li>)}</ul>
    </Card>
  );
}
