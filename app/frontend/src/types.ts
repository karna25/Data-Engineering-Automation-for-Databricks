// Shapes returned by the backend API (app/backend/dbxauto/api.py). Keep in step with the backend.

export type RunStatus =
  | "created" | "intake_complete" | "awaiting_approval" | "approved" | "running" | "awaiting_agent_phase" | "awaiting_clarification"
  | "awaiting_human_decision" | "cancellation_pending"
  | "success" | "partial_success" | "failed" | "blocked" | "cancelled" | "budget_exhausted";

export const TERMINAL_RUN: RunStatus[] = ["success", "partial_success", "failed", "blocked", "cancelled", "budget_exhausted"];

export type ObjectState =
  | "pending" | "contract_ready" | "awaiting_clarification" | "dev_generated" | "qa_generated" | "scanning"
  | "scan_rejected" | "dev_running" | "dev_failed" | "repairing" | "dev_succeeded" | "qa_running" | "qa_error"
  | "qa_repairing" | "qa_passed" | "qa_failed" | "awaiting_human_decision" | "blocked" | "skipped" | "cancelled"
  | "budget_exhausted";

export type Signoff = "pending" | "accepted" | "rejected";

export interface RunObject {
  object_id: string;
  name: string | null;
  state: ObjectState;
  is_terminal: number;
  dev_repairs_used: number;
  qa_repairs_used: number;
  stale: number;
  signoff: Signoff;
  signoff_by: string | null;
  signoff_at: string | null;
  signoff_notes: string | null;
  reason: string | null;
}

export interface Approval {
  version?: number;
  kind?: "approval" | "reapproval";
  expires_at?: string;
  model_budget_usd?: string;
  compute_profile?: string;
  verification?: Record<string, string>;
  approved_by: string;
  at: string;
  object_ids: string[];
  scope: string;
  schemas: Record<string, string>;
  identities: Record<string, string>;
  caps: Record<string, string>;
  dev_slice: boolean;
  expanded_scope: boolean;
  notes: string;
}

export interface RunSummary {
  run_id: string;
  status: RunStatus;
  scope: string | null;
  n_objects: string | null;
  created_at: string;
  instruction: string;
  stop_reason: string | null;
  synthetic: boolean;
  objects: RunObject[];
  signoff_summary: Signoff;
  jobs: { used: number; cap: number };
  approval: Approval | null;
}

export interface Finding {
  severity: "error" | "warning" | "info";
  code: string;
  message: string;
  where: string | null;
}

export interface IntakeReport {
  workbook: string;
  workbook_sha256: string;
  sheets: string[];
  n_objects: number | "unresolved";
  scope: string;
  objects: { object_id: string; name: string | null; target_table: string | null; grain: string | null; mapping_rows: number; mapped_sources: string[] }[];
  sources: { source_id: string | null; file_name: string; declared: boolean; uploaded: boolean; sha256: string | null; rows: number | null; columns: string[] }[];
  findings: Finding[];
  mapping_layout: string | null;
  confirmed_objects?: { object_ids: string[]; by: string; at: string };
}

/** Where an event's facts came from: computed locally, the fake workspace, live Databricks, a labelled test event, or the in-browser mock. */
export type Provenance = "local" | "mock" | "live" | "test";

export interface RunEvent {
  seq: number;
  run_id: string;
  at: string;
  kind: string;
  object_id: string | null;
  payload: Record<string, unknown>;
  synthetic: boolean;
  provenance?: Provenance;
}

export interface Job {
  submission_id: string;
  run_id: string;
  object_id: string;
  kind: "development" | "qa";
  artifact_id: string;
  run_as: string;
  databricks_run_id: string | null;
  state: string;
  result_state: string | null;
  submitted_at: string;
  finished_at: string | null;
  error: string | null;
  failure_class: string | null;
  attempt: number;
}

export interface Evidence {
  id: number;
  object_id: string;
  submission_id: string | null;
  qa_revision_sha: string;
  evidence_path: string | null;
  claimed_sha256: string | null;
  actual_sha256: string | null;
  verdict: string | null;
  outcome: string;
  reason: string;
  at: string;
}

export interface Artifact {
  artifact_id: string;
  run_id: string;
  object_id: string | null;
  artifact_type: string;
  produced_by: string;
  sha256: string;
  parent_id: string | null;
  created_at: string;
  meta_json?: string | null;
}

export interface Clarification {
  clarification_id: string;
  question: string;
  rule_refs: string[];
  asked_by: string;
  asked_at: string;
  answer: string | null;
  question_id?: string;
}

export interface AppConfig {
  compute_profile?: string;
  approval_ttl_hours?: number;
  catalog: string;
  workspace_root?: string;
  caps: Record<string, string>;
  identities: Record<string, string>;
  databricks_mode: "fake" | "live";
  /** What this backend would do for real for an approved run. Both false with the fake workspace and no paid calls. */
  live_execution?: { databricks: boolean; paid_claude: boolean };
}

export interface ApproveRequest {
  object_ids?: string[];
  approved_by: string;
  acknowledge_caps: boolean;
  allow_dev_slice?: boolean;
  allow_expanded_scope?: boolean;
  /** Explicit authorization of live Databricks work and paid Claude calls for this one run. */
  authorize_live?: boolean;
  notes?: string;
}

// ---------------------------------------------------------------- evidence and ledger detail

export interface ModelCall {
  id: number;
  at: string;
  purpose: string;
  input_tokens: number;
  output_tokens: number;
  estimated_cost: string;
  worst_case_cost: string | null;
  max_output_tokens: number | null;
}

export type AssertionStatus = "pass" | "fail" | "error" | "skipped";

export interface QAAssertion {
  assertion_id: string;
  description: string;
  rule_ref: string;
  expected: unknown;
  observed: unknown;
  status: AssertionStatus;
  offending_keys_sample: string[];
  offending_count: number;
}

export interface EvidenceDetail extends Evidence {
  assertions?: QAAssertion[] | null;
  hash_status?: "verified" | "mismatch" | "not_checked";
  provenance?: Provenance;
}

export type AdapterLevel = "MOCK" | "NOT_CONFIGURED" | "UNVERIFIED" | "VERIFIED";

export interface AdapterStatus {
  databricks: {
    adapter: "fake" | "live" | "browser";
    status: AdapterLevel;
    detail: string;
    identities: Record<string, { id: string; status: string }>;
    privileges: string;
    compute_profile: string;
    catalog: string;
  };
  model: { status: AdapterLevel; detail: string };
  agent_phase: string;
  test_events: boolean;
}

export interface StartStep {
  step: string;
  status: string;
  provenance: Provenance;
  detail: string;
}

export interface StartResult {
  status: RunStatus;
  steps: StartStep[];
  message: string;
}

export interface CancelResult {
  status: RunStatus;
  unconfirmed: string[];
  confirmed?: boolean;
  databricks_cancel?: string;
}

export interface RunHistory {
  run_transitions: { at: string; from_status: string | null; to_status: string; reason: string }[];
  object_transitions: { at: string; object_id: string; from_state: string | null; to_state: string; reason: string }[];
  approvals: { version: number; at: string; approved_by: string; kind: string; envelope: Approval }[];
  human_decisions: { at: string; object_id: string; decision: string; by: string; notes: string }[];
  signoffs: { at: string; object_id: string; decision: string; by: string }[];
}

export interface TestEventRequest {
  kind: "clarification" | "scope_change";
  object_id?: string;
  question?: string;
  rule_refs?: string[];
  object_ids?: string[];
}

export type HumanDecision = "accept_finding" | "reject_assertion" | "request_development_change" | "clarify_contract";

export interface ScopeChange {
  approved: string[];
  interpreted: string[];
  dependencies_changed: boolean;
}

/** Workflow milestones shown in the run monitor. */
export const WORKFLOW_STEPS = [
  "intake", "awaiting approval", "planning", "provisioning", "Bronze", "dev generation", "QA generation", "scanning",
  "dev job", "QA job", "repair", "evidence", "report",
] as const;
export type WorkflowStep = (typeof WORKFLOW_STEPS)[number];
