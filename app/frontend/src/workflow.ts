import type { Artifact, RunEvent, RunSummary, WorkflowStep } from "./types";
import { TERMINAL_RUN, WORKFLOW_STEPS } from "./types";

export type StepStatus = "done" | "active" | "waiting" | "todo";

/** Derive each milestone's status from recorded events and artifacts; nothing is inferred from model text. */
export function workflowStatus(run: RunSummary, events: RunEvent[], artifacts: Artifact[]): Record<WorkflowStep, StepStatus> {
  const kinds = new Set(events.map((e) => e.kind));
  const toStates = new Set(events.filter((e) => e.kind === "object_state").map((e) => String(e.payload.to)));
  const jobKinds = new Set(events.filter((e) => e.kind === "job_submitted").map((e) => String(e.payload.kind)));
  const types = new Set(artifacts.map((a) => a.artifact_type));
  const started = new Set(events.filter((e) => e.kind === "start_step" && e.payload.status !== "failed").map((e) => String(e.payload.step)));
  const reached: Record<WorkflowStep, boolean> = {
    intake: true,
    "awaiting approval": kinds.has("approved"),
    planning: kinds.has("planning_started") || events.some((e) => e.kind === "tool_call" && e.payload.role === "planning"),
    provisioning: kinds.has("provisioned") || started.has("provisioning"),
    Bronze: events.some((e) => e.kind === "ingestion" && e.payload.status === "succeeded") || started.has("bronze"),
    "dev generation": types.has("development_notebook"),
    "QA generation": types.has("qa_notebook"),
    scanning: kinds.has("notebook_scanned"),
    "dev job": jobKinds.has("development"),
    "QA job": jobKinds.has("qa"),
    repair: toStates.has("repairing") || toStates.has("qa_repairing"),
    evidence: kinds.has("qa_evidence") || events.some((e) => e.kind === "object_state" && ["qa_passed", "qa_failed", "qa_error"].includes(String(e.payload.to))),
    report: TERMINAL_RUN.includes(run.status),
  };
  const out = {} as Record<WorkflowStep, StepStatus>;
  const waiting = ["intake_complete", "awaiting_approval", "approved", "awaiting_agent_phase", "awaiting_clarification", "awaiting_human_decision"].includes(run.status);
  let lastReached = -1;
  WORKFLOW_STEPS.forEach((s, i) => {
    if (reached[s]) lastReached = i;
  });
  WORKFLOW_STEPS.forEach((s, i) => {
    if (s === "repair" && !reached[s]) out[s] = "todo";
    else if (reached[s] && i < lastReached) out[s] = "done";
    else if (reached[s]) out[s] = TERMINAL_RUN.includes(run.status) ? "done" : waiting ? "waiting" : "active";
    else if (i === lastReached + 1 && run.status === "intake_complete") out[s] = "waiting";
    else out[s] = "todo";
  });
  return out;
}
