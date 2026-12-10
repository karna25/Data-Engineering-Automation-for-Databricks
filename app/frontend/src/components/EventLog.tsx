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
    case "approved": return "Run approved";
    case "cancel_requested": return "Cancellation requested";
    default: return label(e.kind);
  }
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
              {e.synthetic && <Pill tone="warn" title="Produced by a mock or the fake workspace">{(e.payload as { mock?: boolean }).mock ? "mock" : "synthetic"}</Pill>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
