import { href } from "../router";
import { label, OBJECT_STEPS, objectTone } from "../status";
import type { Artifact, Job, RunObject } from "../types";
import { Hash, Pill, StatePill } from "./ui";

function Slot({ kind, artifacts, jobs }: { kind: "development" | "qa"; artifacts: Artifact[]; jobs: Job[] }) {
  const revs = artifacts.filter((a) => a.artifact_type === `${kind}_notebook`);
  const last = revs[revs.length - 1];
  const job = jobs.filter((j) => j.kind === kind).pop();
  return (
    <div className="slot" aria-label={`${kind === "development" ? "Development" : "QA"} notebook`}>
      <div className="slot-head">{kind === "development" ? "Development notebook" : "QA notebook (independent)"}</div>
      {last ? (
        <>
          <div>Revision {revs.length} <Hash value={last.sha256} n={8} /></div>
          <div className="muted">by {last.produced_by}</div>
        </>
      ) : <div className="muted">not generated yet</div>}
      {job && <div>Last job: {job.result_state ?? job.state}{job.failure_class ? `, ${job.failure_class}` : ""}</div>}
    </div>
  );
}

export function ObjectCard({ runId, obj, grain, artifacts, jobs, repairBound }: {
  runId: string; obj: RunObject; grain?: string | null; artifacts: Artifact[]; jobs: Job[]; repairBound: number;
}) {
  const mine = artifacts.filter((a) => a.object_id === obj.object_id);
  const myJobs = jobs.filter((j) => j.object_id === obj.object_id);
  return (
    <article className="object-card" aria-label={`Object ${obj.object_id}`}>
      <header>
        <div>
          <h3>{obj.object_id} · {obj.name}</h3>
          {grain && <div className="muted">{grain}</div>}
        </div>
        <StatePill state={obj.state} tone={objectTone(obj.state)} />
      </header>
      <ol className="mini-steps">
        {OBJECT_STEPS.map((s) => <li key={s.key} className={s.reached.includes(obj.state) ? "reached" : ""}>{s.label}</li>)}
      </ol>
      {obj.reason && <p className="reason">{obj.reason}</p>}
      {obj.stale ? <p className="warning">Built from replaced Bronze data; rebuild before signoff.</p> : null}
      <div className="slots">
        <Slot kind="development" artifacts={mine} jobs={myJobs} />
        <Slot kind="qa" artifacts={mine} jobs={myJobs} />
      </div>
      <footer>
        <span>Repairs: Development {obj.dev_repairs_used}/{repairBound}, QA {obj.qa_repairs_used}/{repairBound}</span>
        <span>Signoff: <Pill tone={obj.signoff === "accepted" ? "good" : obj.signoff === "rejected" ? "bad" : "neutral"}>{label(obj.signoff)}</Pill></span>
        <a href={href({ page: "run", runId, objectId: obj.object_id })}>Details</a>
      </footer>
    </article>
  );
}
