import type {
  AdapterStatus, AppConfig, ApproveRequest, Approval, Artifact, CancelResult, Clarification, EvidenceDetail, HumanDecision, IntakeReport,
  Job, ModelCall, RunEvent, RunHistory, RunSummary, Signoff, StartResult, TestEventRequest,
} from "../types";

export interface NewRun {
  instruction: string;
  workbook: File;
  files: File[];
  /** Mock only: which sample scenario to play after approval. */
  scenario?: MockScenario;
  /** Mock only: the fixture bundle a sample upload came from. */
  sample?: string;
  /** Upload progress, 0 to 1. */
  onProgress?: (fraction: number) => void;
}

export interface Uploaded {
  file: string;
  bytes: number;
  sha256: string;
}

/** Stream callbacks beyond individual events. */
export interface StreamHooks {
  /** The server pruned events older than the last one seen; reload state. */
  onReset?: () => void;
  /** Connection state, for an honest "reconnecting" indicator. */
  onConnection?: (state: "open" | "reconnecting" | "closed") => void;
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
  createRun(input: NewRun): Promise<{ run_id: string; intake: IntakeReport; run: RunSummary; uploads?: Uploaded[] }>;
  adapterStatus(): Promise<AdapterStatus>;
  getIntake(runId: string): Promise<IntakeReport>;
  confirmObjects(runId: string, objectIds: string[]): Promise<IntakeReport>;
  approve(runId: string, body: ApproveRequest): Promise<Approval>;
  /** The safe non-AI start: re-check intake and adapters, provision and load Bronze, then wait for the agent workflow. */
  start(runId: string): Promise<StartResult>;
  cancel(runId: string): Promise<CancelResult>;
  confirmCancel(runId: string): Promise<CancelResult>;
  history(runId: string): Promise<RunHistory>;
  /** Labelled test events that stand in for Claude before it is connected. */
  testEvent(runId: string, body: TestEventRequest): Promise<unknown>;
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
  subscribe(runId: string, after: number, onEvent: (e: RunEvent) => void, hooks?: StreamHooks): () => void;
}
