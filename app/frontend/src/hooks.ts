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
      setEvents((prev) => [...prev, e]);
      if (pending.current) clearTimeout(pending.current);
      pending.current = setTimeout(() => void refresh(), 150);
    });
    return () => {
      unsubscribe();
      if (pending.current) clearTimeout(pending.current);
    };
  }, [api, runId, refresh]);

  return { run, events, jobs, evidence, artifacts, calls, error, refresh };
}
