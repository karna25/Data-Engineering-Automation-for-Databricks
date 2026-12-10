import { Fragment, useEffect, useState } from "react";
import { useApi } from "../api/context";
import { lineDiff } from "../lib/diff";
import { href } from "../router";
import { label, objectTone } from "../status";
import type { Artifact, EvidenceDetail, Job, RunEvent, RunObject, Signoff } from "../types";
import { ErrorNote, Hash, Pill, StatePill, Time } from "./ui";

const TABS = ["Contract", "Notebooks", "QA input manifest", "Evidence", "Jobs", "Tool trace", "Signoff"] as const;
type Tab = (typeof TABS)[number];

type Row = { row: number; values: Record<string, string | null> };
type Sheet = { sheet: string; header: string[]; rows: Row[] };

function ContractTab({ runId, objectId }: { runId: string; objectId: string }) {
  const api = useApi();
  const [data, setData] = useState<{ contract: Record<string, unknown>; sha256: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.contract(runId, objectId).then(setData, (e) => setError(e instanceof Error ? e.message : String(e)));
  }, [api, runId, objectId]);
  if (error) return <ErrorNote message={error} />;
  if (!data) return <p className="muted">Loading…</p>;
  const c = data.contract;
  const obj = c.object as Row & { sheet: string };
  return (
    <div>
      <p className="muted">Source-to-target contract copied verbatim from the DOMD, with sheet and row numbers. Hash <Hash value={data.sha256} />.</p>
      <dl className="facts">
        {Object.entries(obj?.values ?? {}).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd>{v}</dd></Fragment>)}
      </dl>
      {((c.object_rows as Sheet[]) ?? []).map((s) => (
        <details key={s.sheet} open={/mapping/i.test(s.sheet)}>
          <summary>{s.sheet} ({s.rows.length} rows)</summary>
          <div className="scroll-x">
            <table className="table compact">
              <thead><tr><th>Row</th>{s.header.map((h) => <th key={h}>{h}</th>)}</tr></thead>
              <tbody>{s.rows.map((r) => <tr key={r.row}><td>{r.row}</td>{s.header.map((h) => <td key={h}>{r.values[h]}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </details>
      ))}
    </div>
  );
}

function NotebooksTab({ artifacts }: { artifacts: Artifact[] }) {
  const api = useApi();
  const notebooks = artifacts.filter((a) => a.artifact_type.endsWith("_notebook"));
  const [sel, setSel] = useState<string | null>(notebooks[notebooks.length - 1]?.artifact_id ?? null);
  const [text, setText] = useState<{ now: string; parent: string | null }>({ now: "", parent: null });
  const art = notebooks.find((a) => a.artifact_id === sel);
  useEffect(() => {
    if (!art) return;
    void (async () => {
      const now = await api.artifactText(art.artifact_id);
      const parent = art.parent_id ? await api.artifactText(art.parent_id) : null;
      setText({ now, parent });
    })();
  }, [api, art]);
  if (!notebooks.length) return <p className="muted">No notebook revisions yet.</p>;
  return (
    <div className="grid-side">
      <ul className="revisions" aria-label="Notebook revisions">
        {notebooks.map((a) => (
          <li key={a.artifact_id}>
            <button className={a.artifact_id === sel ? "link active" : "link"} onClick={() => setSel(a.artifact_id)}>
              {a.artifact_type === "development_notebook" ? "Development" : "QA"} · {a.artifact_id.split(":").pop()} · {a.produced_by}
            </button>
            <div className="muted"><Hash value={a.sha256} n={8} /></div>
          </li>
        ))}
      </ul>
      <div>
        {art && <p className="muted">{art.parent_id ? `Changes from ${art.parent_id.split(":").pop()}` : "First revision"} · <a href={api.artifactUrl(art.artifact_id)} download={`${art.artifact_id.replace(/[:/]/g, "_")}.py`}>Download</a></p>}
        <pre className="code diff" aria-label="Notebook source">
          {(text.parent !== null ? lineDiff(text.parent, text.now) : text.now.split("\n").map((t) => ({ op: " " as const, text: t }))).map((l, i) => (
            <div key={i} className={l.op === "+" ? "add" : l.op === "-" ? "del" : ""}>{l.op} {l.text}</div>
          ))}
        </pre>
      </div>
    </div>
  );
}

function ManifestTab({ artifacts }: { artifacts: Artifact[] }) {
  const api = useApi();
  const m = artifacts.filter((a) => a.artifact_type === "qa_input_manifest").pop();
  const [text, setText] = useState("");
  useEffect(() => {
    if (m) api.artifactText(m.artifact_id).then(setText, () => setText(""));
  }, [api, m]);
  if (!m) return <p className="muted">No QA input manifest yet. It is stored before the QA notebook is generated.</p>;
  let checks: Record<string, unknown> = {};
  try {
    checks = (JSON.parse(text) as { checks?: Record<string, unknown> }).checks ?? {};
  } catch {
    /* shown raw below */
  }
  return (
    <div>
      <p>
        Every item the QA role received, with its hash. Development artifacts present:{" "}
        <strong>{checks.development_artifacts_present === false ? "none (check passed)" : String(checks.development_artifacts_present ?? "unknown")}</strong>
      </p>
      <pre className="code">{text}</pre>
    </div>
  );
}

function EvidenceTab({ evidence }: { evidence: EvidenceDetail[] }) {
  if (!evidence.length) return <p className="muted">No QA evidence yet.</p>;
  return (
    <div>
      {evidence.map((e) => (
        <section key={e.id} className="evidence">
          <header>
            <StatePill state={e.outcome} tone={e.outcome === "qa_passed" ? "good" : e.outcome === "qa_failed" ? "bad" : "warn"} />
            <span>{e.reason}</span>
          </header>
          <p className="muted">
            {e.outcome === "qa_error" ? "QA error: the evidence could not be trusted (a test or evidence problem, not a data finding)." : e.outcome === "qa_failed" ? "QA failed: an assertion found a real problem in the output." : "QA passed on verified evidence."}
          </p>
          <dl className="facts">
            <dt>Evidence file</dt><dd><code>{e.evidence_path}</code></dd>
            <dt>Hash claimed / actual</dt><dd><Hash value={e.claimed_sha256} /> / <Hash value={e.actual_sha256} /> {e.claimed_sha256 && e.claimed_sha256 === e.actual_sha256 ? <Pill tone="good">match</Pill> : <Pill tone="bad">no match</Pill>}</dd>
            <dt>Submission</dt><dd><code>{e.submission_id}</code></dd>
          </dl>
          {e.assertions && (
            <table className="table compact" aria-label="Assertions">
              <thead><tr><th>ID</th><th>Description</th><th>Rule</th><th>Expected</th><th>Observed</th><th>Status</th></tr></thead>
              <tbody>
                {e.assertions.map((a) => (
                  <tr key={a.assertion_id} className={a.status === "fail" ? "diff-row" : ""}>
                    <td>{a.assertion_id}</td><td>{a.description}</td><td>{a.rule_ref}</td>
                    <td><code>{JSON.stringify(a.expected)}</code></td><td><code>{JSON.stringify(a.observed)}</code></td><td>{a.status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      ))}
    </div>
  );
}

function JobsTab({ jobs }: { jobs: Job[] }) {
  if (!jobs.length) return <p className="muted">No jobs yet.</p>;
  return (
    <table className="table compact">
      <thead><tr><th>Submission</th><th>Kind</th><th>Run as</th><th>Databricks run</th><th>State</th><th>Failure class</th><th>Submitted</th></tr></thead>
      <tbody>
        {jobs.map((j) => (
          <tr key={j.submission_id}>
            <td><code>{j.submission_id}</code></td><td>{j.kind}</td><td>{j.run_as}</td><td><code>{j.databricks_run_id}</code></td>
            <td>{j.result_state ?? j.state}</td><td>{j.failure_class ?? ""}</td><td><Time at={j.submitted_at} /></td>
          </tr>
        ))}
        {jobs.filter((j) => j.error).map((j) => (
          <tr key={`${j.submission_id}-e`}><td colSpan={7}><pre className="code small">{j.error}</pre></td></tr>
        ))}
      </tbody>
    </table>
  );
}

function TraceTab({ events }: { events: RunEvent[] }) {
  const calls = events.filter((e) => e.kind === "tool_call");
  if (!calls.length) return <p className="muted">No tool calls yet.</p>;
  return (
    <ol className="trace">
      {calls.map((e) => (
        <li key={e.seq}>
          <Time at={e.at} /> <strong>{String(e.payload.role)}</strong> called <code>{String(e.payload.tool)}</code>{" "}
          <Pill tone={e.payload.ok ? "good" : "bad"}>{e.payload.ok ? "ok" : String(e.payload.error)}</Pill>
          {typeof e.payload.summary === "string" && <div className="muted">Decision summary: {e.payload.summary}</div>}
        </li>
      ))}
    </ol>
  );
}

function SignoffTab({ runId, obj, onDone }: { runId: string; obj: RunObject; onDone: () => void }) {
  const api = useApi();
  const [notes, setNotes] = useState(obj.signoff_notes ?? "");
  const [error, setError] = useState<string | null>(null);
  async function set(d: Signoff) {
    setError(null);
    try {
      await api.signoff(runId, obj.object_id, d, notes);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <div>
      <p>Signoff is your business decision about this object. It is recorded separately from the technical result ({label(obj.state)}).</p>
      <p>Current: <strong>{label(obj.signoff)}</strong>{obj.signoff_by && <> by {obj.signoff_by} at <Time at={obj.signoff_at} /></>}</p>
      <label>
        Comment
        <textarea aria-label="Signoff comment" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <ErrorNote message={error} />
      <div className="row">
        <button onClick={() => set("accepted")}>Accept</button>
        <button onClick={() => set("rejected")}>Reject</button>
        <button onClick={() => set("pending")}>Reset to pending</button>
      </div>
    </div>
  );
}

export function ObjectDetail({ runId, obj, artifacts, jobs, evidence, events, onChange }: {
  runId: string; obj: RunObject; artifacts: Artifact[]; jobs: Job[]; evidence: EvidenceDetail[]; events: RunEvent[]; onChange: () => void;
}) {
  const [tab, setTab] = useState<Tab>("Contract");
  const mine = artifacts.filter((a) => a.object_id === obj.object_id);
  return (
    <aside className="drawer" aria-label={`${obj.object_id} details`}>
      <header className="drawer-head">
        <h2>{obj.object_id} · {obj.name}</h2>
        <StatePill state={obj.state} tone={objectTone(obj.state)} />
        <a href={href({ page: "run", runId })} aria-label="Close details">Close</a>
      </header>
      <div role="tablist" className="tabs">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "tab active" : "tab"} onClick={() => setTab(t)}>{t}</button>
        ))}
      </div>
      <div role="tabpanel">
        {tab === "Contract" && <ContractTab runId={runId} objectId={obj.object_id} />}
        {tab === "Notebooks" && <NotebooksTab artifacts={mine} />}
        {tab === "QA input manifest" && <ManifestTab artifacts={mine} />}
        {tab === "Evidence" && <EvidenceTab evidence={evidence.filter((e) => e.object_id === obj.object_id)} />}
        {tab === "Jobs" && <JobsTab jobs={jobs.filter((j) => j.object_id === obj.object_id)} />}
        {tab === "Tool trace" && <TraceTab events={events.filter((e) => e.object_id === obj.object_id || (e.kind === "tool_call" && e.payload.role === "planning"))} />}
        {tab === "Signoff" && <SignoffTab runId={runId} obj={obj} onDone={onChange} />}
      </div>
    </aside>
  );
}
