import type { ObjectState, RunObject, RunStatus } from "./types";

const WAITING: ObjectState[] = ["awaiting_clarification", "awaiting_human_decision"];

/** Mirrors the backend roll-up (states.roll_up) for the mock; the backend remains authoritative. */
export function rollUp(objects: Pick<RunObject, "state" | "is_terminal">[], capStopped = false): RunStatus {
  if (objects.some((o) => !o.is_terminal && !WAITING.includes(o.state))) return "running";
  if (capStopped && !objects.every((o) => o.state === "qa_passed" || o.state === "qa_failed")) return "budget_exhausted";
  if (objects.some((o) => o.state === "awaiting_clarification")) return "awaiting_clarification";
  if (objects.some((o) => o.state === "awaiting_human_decision")) return "awaiting_human_decision";
  const passed = objects.filter((o) => o.state === "qa_passed").length;
  if (objects.length && passed === objects.length) return "success";
  if (passed) return "partial_success";
  if (objects.some((o) => o.state === "blocked")) return "blocked";
  return "failed";
}

export type Tone = "neutral" | "active" | "good" | "warn" | "bad" | "wait";

export function runTone(s: RunStatus): Tone {
  switch (s) {
    case "success": return "good";
    case "partial_success": case "budget_exhausted": return "warn";
    case "failed": case "blocked": return "bad";
    case "running": case "cancellation_pending": return "active";
    case "awaiting_approval": case "awaiting_clarification": case "awaiting_human_decision": case "intake_complete": case "approved":
    case "awaiting_agent_phase": return "wait";
    default: return "neutral";
  }
}

export function objectTone(s: ObjectState): Tone {
  if (s === "qa_passed") return "good";
  if (s === "qa_failed" || s === "blocked" || s === "dev_failed" || s === "qa_error" || s === "scan_rejected") return "bad";
  if (s === "cancelled" || s === "skipped" || s === "budget_exhausted") return "warn";
  if (s === "awaiting_clarification" || s === "awaiting_human_decision") return "wait";
  if (s === "pending") return "neutral";
  return "active";
}

export function label(s: string): string {
  const special: Record<string, string> = {
    qa_passed: "QA passed", qa_failed: "QA failed", qa_error: "QA error", qa_running: "QA running", qa_generated: "QA generated",
    qa_repairing: "QA repairing", dev_running: "Development running", dev_failed: "Development failed",
    dev_succeeded: "Development succeeded", dev_generated: "Development generated", partial_success: "Partial success",
    budget_exhausted: "Cap reached", intake_complete: "Intake complete", cancellation_pending: "Cancelling",
    awaiting_agent_phase: "Waiting for agent workflow", approved: "Approved, not started",
  };
  if (special[s]) return special[s];
  const t = s.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}

/** Ordered milestones shown on each object card. */
export const OBJECT_STEPS: { key: string; label: string; reached: ObjectState[] }[] = [
  { key: "contract", label: "Contract", reached: ["contract_ready", "dev_generated", "qa_generated", "scanning", "dev_running", "dev_failed", "repairing", "dev_succeeded", "qa_running", "qa_error", "qa_repairing", "qa_passed", "qa_failed", "awaiting_human_decision"] },
  { key: "dev", label: "Development", reached: ["dev_succeeded", "qa_running", "qa_error", "qa_repairing", "qa_passed", "qa_failed", "awaiting_human_decision"] },
  { key: "qa", label: "QA", reached: ["qa_passed", "qa_failed", "awaiting_human_decision"] },
];
