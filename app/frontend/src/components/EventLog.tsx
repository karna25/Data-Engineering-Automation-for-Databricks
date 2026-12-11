import { label } from "../status";
import type { RunEvent } from "../types";
import { Card, Empty, Pill, Time } from "./ui";

function describe(e: RunEvent): string {
  const p = e.payload as Record<string, unknown>;
  switch (e.kind) {
    case "object_state": return `${label(String(p.from))} → ${label(String(p.to))}${p.reason ? `: ${p.reason}` : ""}`;
    case "run_status": return `Run ${label(String(p.from))} → ${label(String(p.to))}`;
    case "job_submitted": return `${p.kind} job submitted as ${p.run_as}`;
    case "job_state": return `Job ${p.state}${p.result_state ? ` (${p.result_state})` : ""}${p.failure_class ? `, ${p.failure_class}` : ""}`;
    case "ingestion": return `Bronze ingestion attempt ${p.attempt}: ${p.status}, ${p.tables} table(s)`;
    case "provisioned": return `Sandbox provisioned (${p.statements} statements)`;
    case "notebook_scanned": return `Notebook scan: ${p.verdict}`;
    case "tool_call": return `${p.role} called ${p.tool}: ${p.ok ? "ok" : p.error}${p.summary ? `. ${p.summary}` : ""}`;
    case "model_call": return `Model call (${p.purpose}), $${p.estimated_cost}`;
    case "qa_evidence": return `QA evidence recorded: ${label(String(p.outcome))}`;
    case "scope_change": return "Planning found a different object scope; re-approval needed";
    case "clarification_requested": return `Clarification requested: ${p.question}`;
    case "clarification_answered": return "Clarification answered";
    case "human_decision": return `Decision: ${label(String(p.decision))}`;
    case "cap_reached": return `Cap reached: ${p.cap}`;
    case "planning_started": return "Planning started";
    case "signoff": return `Signoff ${p.decision} by ${p.by}`;
    case "approved": return p.kind === "reapproval" ? `Run re-approved (version ${p.version})` : "Run approved";
    case "start_step": return `Safe start, ${p.step}: ${p.status}. ${p.detail}`;
    case "agent_phase_pending": return "Safe checks finished; waiting for the agent workflow. No notebook or job has started";
    case "reconciled_after_restart": return `Reconciled after a backend restart (now ${label(String(p.status))})`;
    case "notebook_imported": return "Notebook imported";
    case "cancel_requested": return "Cancellation requested";
    default: return label(e.kind);
  }
}

const PROVENANCE: Record<string, { text: string; tone: "warn" | "neutral" | "good" | "wait"; title: string }> = {
  mock: { text: "mock", tone: "warn", title: "Produced by the in-browser mock or the backend's fake workspace; nothing ran on Databricks" },
  test: { text: "TEST EVENT", tone: "wait", title: "A labelled test event standing in for Claude, which is not connected yet" },
  local: { text: "local", tone: "neutral", title: "Computed by the local backend; no Databricks or model call" },
  live: { text: "live", tone: "good", title: "Observed from Databricks" },
};

function ProvenancePill({ e }: { e: RunEvent }) {
  const key = e.provenance ?? (e.synthetic ? "mock" : "local");
  const p = PROVENANCE[key] ?? PROVENANCE.local;
  return <Pill tone={p.tone} title={p.title}>{p.text}</Pill>;
}

export function EventLog({ events, objectId }: { events: RunEvent[]; objectId?: string }) {
  const shown = (objectId ? events.filter((e) => e.object_id === objectId) : events).slice().reverse();
  return (
    <Card title="Event timeline" actions={<span className="muted">{shown.length} events, newest first</span>}>
      {shown.length === 0 ? <Empty>No events yet.</Empty> : (
        <ol className="events" aria-label="Event log">
          {shown.map((e) => (
            <li key={e.seq}>
              <Time at={e.at} />
              {e.object_id && <Pill tone="neutral">{e.object_id}</Pill>}
              <span>{describe(e)}</span>
              <ProvenancePill e={e} />
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
