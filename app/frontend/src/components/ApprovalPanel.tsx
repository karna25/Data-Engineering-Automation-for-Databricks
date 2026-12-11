import { useEffect, useState } from "react";
import { useApi } from "../api/context";
import type { AppConfig, IntakeReport, RunSummary, ScopeChange } from "../types";
import { Card, ErrorNote, Pill } from "./ui";

export function layoutLabel(layout: string | null, sheets: string[]): string {
  const lookup = sheets.some((s) => s.toLowerCase().includes("lookup"));
  if (layout === "grouped_two_row") return `Grouped two-row headers, one mapping sheet per object${lookup ? ", with a lookup sheet" : ""}`;
  if (layout === "single_header") return `Single header row, one mapping sheet for all objects${lookup ? ", with a lookup sheet" : ""}`;
  return "Not detected";
}

export function IntakePanel({ intake, scope }: { intake: IntakeReport; scope: string | null }) {
  const errors = intake.findings.filter((f) => f.severity === "error");
  return (
    <Card
      title="Intake report"
      actions={
        <>
          <Pill tone="neutral">Free check: no Claude or Databricks cost</Pill>
          <Pill tone={errors.length ? "bad" : "good"}>{errors.length ? `${errors.length} error(s)` : "Files OK"}</Pill>
        </>
      }
    >
      <dl className="facts">
        <dt>Workbook</dt><dd>{intake.workbook}</dd>
        <dt>Objects found (N)</dt>
        <dd>
          <strong data-testid="n-objects">{String(intake.n_objects)}</strong>{" "}
          <span className="muted">the POC boundary is N = 2</span>
        </dd>
        <dt>Source files</dt><dd data-testid="n-sources">{intake.sources.length}</dd>
        <dt>Worksheets</dt><dd>{intake.sheets.length ? intake.sheets.join(", ") : "none read"}</dd>
        <dt>Mapping layout</dt><dd data-testid="layout">{layoutLabel(intake.mapping_layout, intake.sheets)}</dd>
      </dl>
      {scope === "outside_poc_scope" && <p className="warning" role="alert">N = {String(intake.n_objects)} is outside the two-object POC scope. It needs a separate expanded-scope authorization, which this POC does not offer.</p>}
      {scope === "dev_slice_requires_approval" && <p className="warning">N = 1. You can approve this as a one-object development slice; it is not the full two-object acceptance run.</p>}
      {scope === "needs_user_confirmation" && <p className="warning">N is unresolved: no object inventory was found. Intake never guesses N from the number of files. Confirm the object IDs below.</p>}
      {intake.objects.length > 0 && (
        <>
          <h3>Candidate objects</h3>
          <table className="table compact">
            <thead><tr><th>ID</th><th>Name</th><th>Target table</th><th>Grain</th><th>Mapping rows</th><th>Sources</th></tr></thead>
            <tbody>
              {intake.objects.map((o) => (
                <tr key={o.object_id}><td>{o.object_id}</td><td>{o.name}</td><td><code>{o.target_table}</code></td><td>{o.grain}</td><td>{o.mapping_rows}</td><td>{o.mapped_sources.join(", ")}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <h3>Source inventory</h3>
      <table className="table compact">
        <thead><tr><th>File</th><th>Declared</th><th>Uploaded</th><th>Rows</th><th>Columns</th></tr></thead>
        <tbody>
          {intake.sources.map((s) => (
            <tr key={s.file_name}>
              <td>{s.file_name}</td><td>{s.declared ? "yes" : <strong className="bad">no</strong>}</td>
              <td>{s.uploaded ? "yes" : <strong className="bad">missing</strong>}</td><td>{s.rows ?? ""}</td><td>{s.columns.length || ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {intake.findings.length > 0 && (
        <>
          <h3>Findings</h3>
          <ul className="findings">
            {intake.findings.map((f, i) => (
              <li key={i} className={`finding-${f.severity}`}><strong>{f.severity}</strong> {f.message} {f.where && <span className="muted">({f.where})</span>}</li>
            ))}
          </ul>
        </>
      )}
    </Card>
  );
}

const CAP = (c: Record<string, string>, k: string) => c[k] ?? "?";

/** True when approving would start real Databricks work or paid Claude calls. */
export function needsLiveAuthorization(config: AppConfig | null): boolean {
  return Boolean(config?.live_execution?.databricks || config?.live_execution?.paid_claude);
}

function LiveAuthorization({ config, runId, checked, onChange }: { config: AppConfig; runId: string; checked: boolean; onChange: (v: boolean) => void }) {
  const live = config.live_execution ?? { databricks: false, paid_claude: false };
  return (
    <section className="subcard" aria-label="Live authorization" data-testid="live-authorization">
      <h3>Live execution <Pill tone="wait">needs your authorization</Pill></h3>
      <ul className="plain">
        {live.databricks && <li>Creates this run's schemas and volumes in <code>{config.catalog}</code>, loads Bronze on the configured SQL warehouse, imports notebooks and submits up to <strong>{CAP(config.caps, "max_notebook_jobs")}</strong> billable serverless jobs, run as the Development and QA principals.</li>}
        {live.paid_claude && <li>Makes paid Claude calls, each checked against the configured per-run model budget before it is sent.</li>}
      </ul>
      <label className="check">
        <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} /> I authorize live execution for run <code>{runId}</code> only
      </label>
    </section>
  );
}

export function ApprovalPanel({ run, intake, onDone }: { run: RunSummary; intake: IntakeReport; onDone: () => void }) {
  const api = useApi();
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [ack, setAck] = useState(false);
  const [liveOk, setLiveOk] = useState(false);
  const [devSlice, setDevSlice] = useState(false);
  const [ids, setIds] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.config().then(setConfig, (e) => setError(String(e)));
  }, [api]);

  const unresolved = run.scope === "needs_user_confirmation";
  const errors = intake.findings.some((f) => f.severity === "error");
  const outside = run.scope === "outside_poc_scope";
  const slice = run.scope === "dev_slice_requires_approval";
  const objectIds = intake.confirmed_objects?.object_ids ?? intake.objects.map((o) => o.object_id);

  async function confirm() {
    setError(null);
    try {
      await api.confirmObjects(run.run_id, ids.split(/[\s,]+/).filter(Boolean));
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      await api.approve(run.run_id, { approved_by: "local-user", acknowledge_caps: ack, allow_dev_slice: devSlice,
        authorize_live: needsLiveAuthorization(config) && liveOk });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const caps = config?.caps ?? {};
  return (
    <Card title="Approve this run" className="approval">
      <p>
        This is the only step that allows chargeable work. Until you approve, no model call is made and nothing is created in Databricks. The
        approval covers exactly what is listed here; any change of scope, limit or privilege asks you again.
        {config?.approval_ttl_hours ? ` It expires after ${config.approval_ttl_hours} hours.` : ""}
      </p>
      {unresolved && (
        <div className="callout">
          <p>Enter the object IDs this run should build.</p>
          <div className="row">
            <input aria-label="Object IDs" placeholder="O01, O02" value={ids} onChange={(e) => setIds(e.target.value)} />
            <button type="button" onClick={confirm} disabled={!ids.trim()}>Confirm objects</button>
          </div>
        </div>
      )}
      {errors && <p className="error">Fix the intake errors above and upload again before approving.</p>}
      <div className="grid-2">
        <section className="subcard" aria-label="Model budget">
          <h3>Model budget (Claude)</h3>
          <p className="big">Configured limit <span className="muted">per workflow run</span></p>
          <p className="muted">Up to {CAP(caps, "max_output_tokens_per_request")} output tokens per request. Each call is checked against the remaining budget before it is sent.</p>
        </section>
        <section className="subcard" aria-label="Databricks compute">
          <h3>Databricks compute <Pill tone="wait">proposed / not confirmed</Pill></h3>
          <ul className="plain">
            <li><strong>{CAP(caps, "max_notebook_jobs")}</strong> notebook job submissions</li>
            <li><strong>{CAP(caps, "max_ingestion_attempts")}</strong> Bronze ingestion attempts</li>
            <li><strong>{CAP(caps, "job_timeout_minutes")}</strong> minutes per job, <strong>{CAP(caps, "run_elapsed_minutes")}</strong> minutes per run</li>
            <li><strong>{CAP(caps, "repair_rounds_per_notebook")}</strong> repair rounds per notebook</li>
          </ul>
        </section>
      </div>
      <dl className="facts">
        <dt>Objects</dt><dd data-testid="approval-objects">{objectIds.join(", ") || "none"} ({objectIds.length} object{objectIds.length === 1 ? "" : "s"}, {objectIds.length * 2} notebooks)</dd>
        <dt>Target catalog</dt><dd><code>{config?.catalog ?? "poc_dev"}</code></dd>
        <dt>Per-run schemas</dt><dd><code>run_{run.run_id}_bronze</code>, <code>_curated</code>, <code>_evidence</code></dd>
        <dt>Workspace path</dt><dd><code>{config?.workspace_root ?? "/Workspace/Shared/databricks_automation/runs"}/{run.run_id}/</code> (allowlisted)</dd>
        {config?.compute_profile && <><dt>Compute profile</dt><dd><code>{config.compute_profile}</code> <Pill tone="wait">proposed</Pill></dd></>}
        <dt>Identities <Pill tone="wait">unverified</Pill></dt>
        <dd>{config ? `orchestrator ${config.identities.orchestrator}; Development ${config.identities.development} (writes curated only); QA ${config.identities.qa} (read-only, writes evidence only)` : "…"}</dd>
      </dl>
      {slice && (
        <label className="check">
          <input type="checkbox" checked={devSlice} onChange={(e) => setDevSlice(e.target.checked)} /> Approve a one-object development slice
        </label>
      )}
      <label className="check">
        <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I approve these objects, identities, schemas and limits for this run
      </label>
      {config && needsLiveAuthorization(config) && <LiveAuthorization config={config} runId={run.run_id} checked={liveOk} onChange={setLiveOk} />}
      <ErrorNote message={error} />
      <button className="primary" onClick={approve} disabled={!ack || busy || errors || unresolved || outside || (slice && !devSlice) || (needsLiveAuthorization(config) && !liveOk)}>
        {busy ? "Approving…" : api.mode === "mock" ? "Approve and start" : "Approve"}
      </button>
    </Card>
  );
}

export function ScopeChangePanel({ run, change, onDone }: { run: RunSummary; change: ScopeChange; onDone: () => void }) {
  const api = useApi();
  const [ack, setAck] = useState(false);
  const [liveOk, setLiveOk] = useState(false);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [error, setError] = useState<string | null>(null);
  const all = [...new Set([...change.approved, ...change.interpreted])].sort();

  useEffect(() => {
    api.config().then(setConfig, () => setConfig(null));
  }, [api]);

  async function act(kind: "approve" | "end") {
    setError(null);
    try {
      if (kind === "approve") {
        await api.approve(run.run_id, {
          approved_by: "local-user", acknowledge_caps: ack, object_ids: change.interpreted,
          allow_dev_slice: change.interpreted.length === 1, allow_expanded_scope: change.interpreted.length > 2,
          authorize_live: needsLiveAuthorization(config) && liveOk,
        });
      }
      else await api.cancel(run.run_id);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <Card title="Scope changed: approval needed again" className="approval">
      <p>Planning read the approved contracts and found a different set of objects. No Databricks work starts until you approve the new scope or end the run. Model spend already used for planning stays recorded.</p>
      <table className="table compact" aria-label="Scope difference">
        <thead><tr><th>Object</th><th>Approved</th><th>Planning found</th></tr></thead>
        <tbody>
          {all.map((o) => {
            const a = change.approved.includes(o);
            const b = change.interpreted.includes(o);
            return <tr key={o} className={a !== b ? "diff-row" : ""}><td>{o}</td><td>{a ? "yes" : "—"}</td><td>{b ? "yes" : "—"}</td></tr>;
          })}
        </tbody>
      </table>
      {change.dependencies_changed && <p className="warning">An object also needs a source the approval did not list.</p>}
      {change.interpreted.length === 1 && <p className="warning">The new scope has one object. Approving it also approves a one-object development slice.</p>}
      {change.interpreted.length > 2 && <p className="warning">The new scope is outside the two-object POC and needs an expanded-scope authorization.</p>}
      <label className="check"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> I approve the new scope</label>
      {config && needsLiveAuthorization(config) && <LiveAuthorization config={config} runId={run.run_id} checked={liveOk} onChange={setLiveOk} />}
      <ErrorNote message={error} />
      <div className="row">
        <button className="primary" disabled={!ack || (needsLiveAuthorization(config) && !liveOk)} onClick={() => act("approve")}>Approve new scope</button>
        <button onClick={() => act("end")}>End run</button>
      </div>
    </Card>
  );
}
