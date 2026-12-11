import { useState, type FormEvent } from "react";
import { useApi } from "../api/context";
import { CATALOG } from "../api/mock";
import type { MockScenario } from "../api/types";
import { formatBytes } from "../lib/diff";
import { navigate } from "../router";
import { ErrorNote, Pill } from "./ui";

export const DEFAULT_INSTRUCTION =
  "Build and independently test the curated objects described in the DOMD, using only the approved sources, schemas and limits.";

const SCENARIOS: { value: MockScenario; label: string }[] = [
  { value: "standard", label: "Standard: one object needs a repair, then fails a real QA assertion" },
  { value: "clarification", label: "Clarification: planning asks about a business rule" },
  { value: "scope_change", label: "Scope change: planning finds a third object" },
  { value: "cap_reached", label: "Cap reached: the job cap stops the run" },
];

function sampleFiles(key: string): { workbook: File; files: File[] } {
  const b = CATALOG[key];
  const blank = (size: number, name: string, type: string) => new File([new Uint8Array(size)], name, { type });
  return {
    workbook: blank(b.workbook.size, b.workbook.name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    files: b.files.map((f) => blank(f.size, f.name, "text/csv")),
  };
}

export function NewRunForm() {
  const api = useApi();
  const [instruction, setInstruction] = useState(DEFAULT_INSTRUCTION);
  const [workbook, setWorkbook] = useState<File | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [scenario, setScenario] = useState<MockScenario>("standard");
  const [sample, setSample] = useState<string | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  function loadSample(key: string) {
    const s = sampleFiles(key);
    setWorkbook(s.workbook);
    setFiles(s.files);
    setSample(key);
    setError(null);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!workbook) return setError("Choose the DOMD workbook (.xlsx).");
    setBusy(true);
    setError(null);
    try {
      setProgress(0);
      const res = await api.createRun({
        instruction, workbook, files, scenario: api.mode === "mock" ? scenario : undefined, sample: api.mode === "mock" ? sample : undefined,
        onProgress: setProgress,
      });
      navigate({ page: "run", runId: res.run_id });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
      setProgress(null);
    }
  }

  return (
    <form className="new-run" onSubmit={submit} aria-label="New run">
      <label>
        Instruction
        <textarea value={instruction} onChange={(e) => setInstruction(e.target.value)} rows={3} required maxLength={4000} />
      </label>
      <p className="hint">
        The instruction guides a future, bounded run. It cannot widen the approved objects, schemas, identities or limits, and nothing runs until
        you approve.
      </p>
      <div className="row">
        <label>
          DOMD workbook (.xlsx)
          <input type="file" accept=".xlsx" aria-label="DOMD workbook" onChange={(e) => { setWorkbook(e.target.files?.[0] ?? null); setSample(undefined); }} />
        </label>
        <label>
          Source files (.csv)
          <input type="file" accept=".csv" multiple aria-label="Source files" onChange={(e) => { setFiles(Array.from(e.target.files ?? [])); setSample(undefined); }} />
        </label>
      </div>
      {api.mode === "mock" && (
        <div className="samples" aria-label="Sample bundles">
          <span><Pill tone="warn">SAMPLE</Pill> Load a fixture bundle:</span>
          {Object.entries(CATALOG).map(([key, b]) => (
            <button type="button" key={key} onClick={() => loadSample(key)}>{b.title}</button>
          ))}
          <label className="inline">
            Mock scenario
            <select aria-label="Mock scenario" value={scenario} onChange={(e) => setScenario(e.target.value as MockScenario)}>
              {SCENARIOS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
            </select>
          </label>
        </div>
      )}
      {(workbook || files.length > 0) && (
        <table className="table compact" aria-label="Selected files">
          <thead><tr><th>File</th><th>Size</th><th>Check</th></tr></thead>
          <tbody>
            {workbook && (
              <tr><td>{workbook.name}</td><td>{formatBytes(workbook.size)}</td><td>{workbook.name.toLowerCase().endsWith(".xlsx") ? "workbook" : <strong className="bad">not .xlsx</strong>}</td></tr>
            )}
            {files.map((f) => (
              <tr key={f.name}><td>{f.name}</td><td>{formatBytes(f.size)}</td><td>{f.name.toLowerCase().endsWith(".csv") ? "source file" : <strong className="bad">not .csv</strong>}</td></tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="hint">
        {files.length} source file{files.length === 1 ? "" : "s"} selected. <strong>Free check: no Claude or Databricks cost.</strong> Intake runs
        locally, counts the objects and checks the files before anything chargeable can start.
      </p>
      {busy && progress !== null && api.mode === "http" && (
        <div className="upload-progress">
          <progress aria-label="Upload progress" max={1} value={progress} /> {progress < 1 ? `Uploading ${Math.round(progress * 100)}%` : "Checking files…"}
        </div>
      )}
      <ErrorNote message={error} />
      <button type="submit" className="primary" disabled={busy}>{busy ? "Checking files…" : "Run free intake check"}</button>
    </form>
  );
}
