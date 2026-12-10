import type {
  AppConfig, ApproveRequest, Approval, Artifact, Clarification, EvidenceDetail, HumanDecision, IntakeReport, Job, ModelCall, RunEvent,
  RunSummary, Signoff,
} from "../types";

export interface NewRun {
  instruction: string;
  workbook: File;
  files: File[];
  /** Mock only: which sample scenario to play after approval. */
  scenario?: MockScenario;
  /** Mock only: the fixture bundle a sample upload came from. */
  sample?: string;
}

export type MockScenario = "standard" | "clarification" | "scope_change" | "cap_reached";

/** Everything the UI needs from the backend. A mock and an HTTP implementation both satisfy it. */
export interface Api {
  /** "mock" data is invented in the browser; "http" talks to the local backend. */
  readonly mode: "mock" | "http";
  health(): Promise<{ status: string; version: string; databricks: string }>;
  config(): Promise<AppConfig>;
  listRuns(): Promise<RunSummary[]>;
  getRun(runId: string): Promise<RunSummary>;
  createRun(input: NewRun): Promise<{ run_id: string; intake: IntakeReport; run: RunSummary }>;
  getIntake(runId: string): Promise<IntakeReport>;
  confirmObjects(runId: string, objectIds: string[]): Promise<IntakeReport>;
  approve(runId: string, body: ApproveRequest): Promise<Approval>;
  /** Phase 4 runs these deterministic steps from the UI; later the harness does. */
  provision(runId: string): Promise<unknown>;
  ingest(runId: string): Promise<{ status: string; errors: string[] }>;
  cancel(runId: string): Promise<{ status: string; unconfirmed: string[] }>;
  signoff(runId: string, objectId: string, decision: Signoff, notes: string): Promise<RunSummary>;
  jobs(runId: string): Promise<Job[]>;
  evidence(runId: string): Promise<EvidenceDetail[]>;
  modelCalls(runId: string): Promise<ModelCall[]>;
  /** A person's decision on a genuine QA failure (awaiting_human_decision). */
  humanDecision(runId: string, objectId: string, decision: HumanDecision, notes: string): Promise<RunSummary>;
  artifacts(runId: string): Promise<Artifact[]>;
  artifactText(artifactId: string): Promise<string>;
  artifactUrl(artifactId: string): string;
  contract(runId: string, objectId: string): Promise<{ contract: Record<string, unknown>; artifact_id: string; sha256: string }>;
  clarifications(runId: string, objectId: string): Promise<Clarification[]>;
  answerClarification(runId: string, objectId: string, clarificationId: string, answer: string): Promise<unknown>;
  events(runId: string, after?: number): Promise<RunEvent[]>;
  /** Live events; returns an unsubscribe function. */
  subscribe(runId: string, after: number, onEvent: (e: RunEvent) => void): () => void;
}
