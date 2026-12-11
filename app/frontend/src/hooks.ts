import { useCallback, useEffect, useRef, useState } from "react";
import { useApi } from "./api/context";
import type { Artifact, EvidenceDetail, Job, ModelCall, RunEvent, RunSummary } from "./types";

export interface RunData {
  run: RunSummary | null;
  events: RunEvent[];
  jobs: Job[];
  evidence: EvidenceDetail[];
  artifacts: Artifact[];
  calls: ModelCall[];
  error: string | null;
  refresh: () => Promise<void>;
  connection: "open" | "reconnecting" | "closed";
}

/** Loads a run and keeps it current from the event stream. */
export function useRun(runId: string): RunData {
  const api = useApi();
  const [run, setRun] = useState<RunSummary | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [evidence, setEvidence] = useState<EvidenceDetail[]>([]);
  const [calls, setCalls] = useState<ModelCall[]>([]);
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [connection, setConnection] = useState<"open" | "reconnecting" | "closed">("open");
  const pending = useRef<ReturnType<typeof setTimeout> | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [r, j, e, a, m] = await Promise.all([api.getRun(runId), api.jobs(runId), api.evidence(runId), api.artifacts(runId), api.modelCalls(runId)]);
      setCalls(m);
      setRun(r);
      setJobs(j);
      setEvidence(e);
      setArtifacts(a);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [api, runId]);

  useEffect(() => {
    setEvents([]);
    void refresh();
    const seen = new Set<number>();
    const unsubscribe = api.subscribe(runId, 0, (e) => {
      if (seen.has(e.seq)) return;
      seen.add(e.seq);
      // Keep the timeline in seq order even if a reconnect delivers out of order.
      setEvents((prev) => (prev.length && prev[prev.length - 1].seq > e.seq ? [...prev, e].sort((a, b) => a.seq - b.seq) : [...prev, e]));
      if (pending.current) clearTimeout(pending.current);
      pending.current = setTimeout(() => void refresh(), 150);
    }, {
      onReset: () => {
        void api.events(runId, 0).then((all) => {
          all.forEach((e) => seen.add(e.seq));
          setEvents(all);
        });
        void refresh();
      },
      onConnection: (c) => {
        setConnection(c);
        if (c === "open") void refresh();
      },
    });
    return () => {
      unsubscribe();
      if (pending.current) clearTimeout(pending.current);
    };
  }, [api, runId, refresh]);

  return { run, events, jobs, evidence, artifacts, calls, error, refresh, connection };
}
