import type {
  AdapterStatus, AppConfig, ApproveRequest, Approval, Artifact, CancelResult, Clarification, EvidenceDetail, HumanDecision, IntakeReport,
  Job, ModelCall, RunEvent, RunHistory, RunSummary, Signoff, StartResult, TestEventRequest,
} from "../types";
import type { Api, NewRun, StreamHooks, Uploaded } from "./types";

/** What to tell a person for each backend error code. */
const ACTIONS: Record<string, string> = {
  approval_required: "Approve the run first.",
  approval_expired: "The approval has expired. Review the run and approve it again.",
  approval_stale: "Something the approval covered has changed. Review the run and approve it again.",
  scope_conflict: "The object list does not match the approved scope.",
  invalid_state: "The run is not in a state that allows this.",
  not_found: "It may belong to another run, or no longer exist.",
  validation: "Check the values you entered.",
  invalid_upload: "Choose a different file.",
  upload_too_large: "Upload smaller files.",
  rate_limited: "Wait a minute, then try again.",
  permission_denied: "A Databricks permission is missing. Nothing was changed.",
  adapter_unavailable: "Databricks is not configured for this backend.",
  evidence_corrupt: "Stored content no longer matches its hash. Do not trust this artifact.",
  eval_path_denied: "Evaluator files are never available to the app.",
  NOT_IMPLEMENTED_AGENT_PHASE: "This runs only when the agent workflow is enabled.",
  test_events_disabled: "Test events need the fake workspace.",
  cap_reached: "A run limit was reached.",
  network: "The backend did not answer. Check that it is running on this machine.",
};

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(`${message}${ACTIONS[code] ? ` ${ACTIONS[code]}` : ""}`);
    this.name = "ApiError";
  }

  static async from(r: Response): Promise<ApiError> {
    let body: unknown = null;
    try {
      body = await r.json();
    } catch {
      /* not JSON */
    }
    const d = (body as { detail?: unknown } | null)?.detail;
    if (d && typeof d === "object" && "code" in d) {
      const o = d as { code: string; message: string };
      return new ApiError(r.status, o.code, o.message);
    }
    return new ApiError(r.status, `http_${r.status}`, typeof d === "string" ? d : `Request failed (${r.status})`);
  }
}

type EventSourceLike = Pick<EventSource, "addEventListener" | "close" | "readyState"> & { onerror: ((e: Event) => void) | null; onopen: ((e: Event) => void) | null };

/** Talks to the local FastAPI backend. The Vite dev server proxies /api to it, so the base is usually empty. */
export class HttpApi implements Api {
  readonly mode = "http" as const;

  constructor(
    private base = "",
    private fetchFn: typeof fetch = (...a) => fetch(...a),
    private openStream: (url: string) => EventSourceLike = (url) => new EventSource(url),
  ) {}

  private async req<T>(path: string, init?: RequestInit): Promise<T> {
    let r: Response;
    try {
      r = await this.fetchFn(this.base + path, init);
    } catch {
      throw new ApiError(0, "network", "Could not reach the backend.");
    }
    if (!r.ok) throw await ApiError.from(r);
    return (await r.json()) as T;
  }

  private post<T>(path: string, body?: unknown): Promise<T> {
    return this.req<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  }

  private run(id: string, rest = ""): string {
    return `/api/runs/${encodeURIComponent(id)}${rest}`;
  }

  health() { return this.req<{ status: string; version: string; databricks: string }>("/api/health"); }
  config() { return this.req<AppConfig>("/api/config"); }
  adapterStatus() { return this.req<AdapterStatus>("/api/adapter-status"); }
  listRuns() { return this.req<RunSummary[]>("/api/runs"); }
  getRun(id: string) { return this.req<RunSummary>(this.run(id)); }
  getIntake(id: string) { return this.req<IntakeReport>(this.run(id, "/intake")); }
  confirmObjects(id: string, objectIds: string[]) { return this.post<IntakeReport>(this.run(id, "/confirm-objects"), { object_ids: objectIds }); }
  approve(id: string, body: ApproveRequest) { return this.post<Approval>(this.run(id, "/approve"), body); }
  start(id: string) { return this.post<StartResult>(this.run(id, "/start")); }
  cancel(id: string) { return this.post<CancelResult>(this.run(id, "/cancel")); }
  confirmCancel(id: string) { return this.post<CancelResult>(this.run(id, "/cancel/confirm")); }
  history(id: string) { return this.req<RunHistory>(this.run(id, "/history")); }
  testEvent(id: string, body: TestEventRequest) { return this.post<unknown>(this.run(id, "/test-events"), body); }
  jobs(id: string) { return this.req<Job[]>(this.run(id, "/jobs")); }
  evidence(id: string) { return this.req<EvidenceDetail[]>(this.run(id, "/evidence")); }
  modelCalls(id: string) { return this.req<ModelCall[]>(this.run(id, "/model-calls")); }
  artifacts(id: string) { return this.req<Artifact[]>(this.run(id, "/artifacts")); }
  events(id: string, after = 0) { return this.req<RunEvent[]>(this.run(id, `/events?after=${after}`)); }

  signoff(id: string, objectId: string, decision: Signoff, notes: string) {
    return this.post<RunSummary>(this.run(id, `/objects/${encodeURIComponent(objectId)}/signoff`), { decision, notes });
  }

  humanDecision(id: string, objectId: string, decision: HumanDecision, notes: string) {
    return this.post<RunSummary>(this.run(id, `/objects/${encodeURIComponent(objectId)}/decision`), { decision, notes });
  }

  contract(id: string, objectId: string) {
    return this.req<{ contract: Record<string, unknown>; artifact_id: string; sha256: string }>(this.run(id, `/objects/${encodeURIComponent(objectId)}/contract`));
  }

  clarifications(id: string, objectId: string) {
    return this.req<Clarification[]>(this.run(id, `/objects/${encodeURIComponent(objectId)}/clarifications`));
  }

  answerClarification(id: string, objectId: string, clarificationId: string, answer: string) {
    return this.post<unknown>(this.run(id, `/objects/${encodeURIComponent(objectId)}/clarifications/${encodeURIComponent(clarificationId)}/answer`), { answer });
  }

  artifactUrl(artifactId: string) {
    return `${this.base}/api/artifacts/${encodeURIComponent(artifactId)}`;
  }

  async artifactText(artifactId: string) {
    let r: Response;
    try {
      r = await this.fetchFn(this.artifactUrl(artifactId));
    } catch {
      throw new ApiError(0, "network", "Could not reach the backend.");
    }
    if (!r.ok) throw await ApiError.from(r);
    return r.text();
  }

  /** Multipart upload with progress. Uses XMLHttpRequest because fetch reports no upload progress. */
  createRun(input: NewRun): Promise<{ run_id: string; intake: IntakeReport; run: RunSummary; uploads?: Uploaded[] }> {
    const form = new FormData();
    form.append("instruction", input.instruction);
    form.append("workbook", input.workbook, input.workbook.name);
    for (const f of input.files) form.append("files", f, f.name);
    if (typeof XMLHttpRequest === "undefined" || !input.onProgress) {
      return this.req("/api/runs", { method: "POST", body: form });
    }
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", `${this.base}/api/runs`);
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable) input.onProgress?.(e.loaded / e.total);
      };
      xhr.onerror = () => reject(new ApiError(0, "network", "Could not reach the backend."));
      xhr.onload = () => {
        const res = new Response(xhr.responseText, { status: xhr.status, headers: { "Content-Type": "application/json" } });
        if (xhr.status >= 200 && xhr.status < 300) {
          input.onProgress?.(1);
          res.json().then(resolve, reject);
        } else {
          ApiError.from(res).then(reject, reject);
        }
      };
      xhr.send(form);
    });
  }

  /**
   * Server-Sent Events from the persisted log. EventSource reconnects by itself and sends Last-Event-ID, so the
   * server resumes after the last event received; `seen` drops any duplicate, and order follows `seq`.
   */
  subscribe(id: string, after: number, onEvent: (e: RunEvent) => void, hooks: StreamHooks = {}) {
    const seen = new Set<number>();
    let closed = false;
    const es = this.openStream(`${this.base}${this.run(id, `/stream?after=${after}`)}`);
    es.addEventListener("run_event", (msg) => {
      const e = JSON.parse((msg as MessageEvent).data) as RunEvent;
      if (seen.has(e.seq)) return;
      seen.add(e.seq);
      onEvent(e);
    });
    es.addEventListener("reset", () => hooks.onReset?.());
    es.addEventListener("end", () => {
      closed = true;
      es.close();
      hooks.onConnection?.("closed");
    });
    es.onopen = () => hooks.onConnection?.("open");
    es.onerror = () => {
      if (!closed) hooks.onConnection?.("reconnecting");
    };
    return () => {
      closed = true;
      es.close();
    };
  }
}
