import { useEffect, useState } from "react";
import { useApi } from "../api/context";
import type { Clarification, EvidenceDetail, HumanDecision, RunObject } from "../types";
import { Card, ErrorNote, Pill } from "./ui";

type Row = { row: number; values: Record<string, string | null> };
type Sheet = { sheet: string; rows: Row[] };

/** Find the DOMD rows a question refers to, by rule ID, in the object's contract. */
function rulesFor(contract: Record<string, unknown> | null, refs: string[]): { sheet: string; row: Row }[] {
  if (!contract) return [];
  const out: { sheet: string; row: Row }[] = [];
  for (const s of (contract.object_rows as Sheet[] | undefined) ?? []) {
    for (const r of s.rows) {
      if (Object.values(r.values).some((v) => v && refs.includes(v))) out.push({ sheet: s.sheet, row: r });
    }
  }
  return out.slice(0, 6);
}

export function ClarificationPanel({ runId, obj, onDone }: { runId: string; obj: RunObject; onDone: () => void }) {
  const api = useApi();
  const [items, setItems] = useState<Clarification[]>([]);
  const [contract, setContract] = useState<Record<string, unknown> | null>(null);
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.clarifications(runId, obj.object_id).then(setItems, (e) => setError(String(e)));
    api.contract(runId, obj.object_id).then((c) => setContract(c.contract), () => setContract(null));
  }, [api, runId, obj.object_id, obj.state]);

  const open = items.filter((c) => !c.answer);
  if (!open.length) return null;
  const q = open[0];

  async function submit() {
    setError(null);
    try {
      await api.answerClarification(runId, obj.object_id, q.clarification_id, answer);
      setAnswer("");
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <Card title={`${obj.object_id} needs a clarification`} className="decision" actions={<Pill tone="wait">awaiting clarification</Pill>}>
      <p className="question">{q.question}</p>
      <p className="muted">Asked by the {q.asked_by} role. Rules referenced: {q.rule_refs.join(", ") || "none"}.</p>
      {rulesFor(contract, q.rule_refs).map(({ sheet, row }) => (
        <blockquote key={`${sheet}-${row.row}`} className="domd-row">
          <span className="muted">{sheet}, row {row.row}:</span> {Object.values(row.values).filter(Boolean).join(" · ")}
        </blockquote>
      ))}
      <label>
        Your answer (recorded with your name and time, and added to the object's contract)
        <textarea aria-label="Clarification answer" rows={3} value={answer} onChange={(e) => setAnswer(e.target.value)} />
      </label>
      <ErrorNote message={error} />
      <button className="primary" disabled={!answer.trim()} onClick={submit}>Record answer</button>
    </Card>
  );
}

const DECISIONS: { value: HumanDecision; label: string; help: string }[] = [
  { value: "accept_finding", label: "Accept the finding", help: "Keep the QA failure as the object's result (qa_failed)." },
  { value: "reject_assertion", label: "Reject the assertion", help: "Record that the assertion is wrong. QA is not edited and the result stays qa_failed." },
  { value: "request_development_change", label: "Authorize a Development change", help: "The Development notebook is repaired; QA assertions stay unchanged." },
  { value: "clarify_contract", label: "Clarify the contract", help: "The rule was unclear; QA is regenerated from a new input manifest." },
];

export function HumanDecisionPanel({ runId, obj, evidence, onDone }: { runId: string; obj: RunObject; evidence: EvidenceDetail[]; onDone: () => void }) {
  const api = useApi();
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const last = evidence.filter((e) => e.object_id === obj.object_id && e.outcome === "qa_failed").pop();
  const failing = last?.assertions?.filter((a) => a.status === "fail") ?? [];

  async function decide(d: HumanDecision) {
    setError(null);
    try {
      await api.humanDecision(runId, obj.object_id, d, notes);
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <Card title={`${obj.object_id}: QA found a real failure`} className="decision" actions={<Pill tone="wait">awaiting your decision</Pill>}>
      <p>
        A QA assertion failed on evidence whose hash was verified. This is a finding about the data or the code, not a broken test, so nothing is
        regenerated automatically.
      </p>
      {failing.map((a) => (
        <div key={a.assertion_id} className="assertion fail">
          <strong>{a.assertion_id}</strong> {a.description} <span className="muted">({a.rule_ref})</span>
          <div>Expected: <code>{JSON.stringify(a.expected)}</code> Observed: <code>{JSON.stringify(a.observed)}</code></div>
          {a.offending_keys_sample.length > 0 && <div>Sample keys: {a.offending_keys_sample.join(", ")} ({a.offending_count} total)</div>}
        </div>
      ))}
      <label>
        Notes
        <textarea aria-label="Decision notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      <ErrorNote message={error} />
      <div className="decisions">
        {DECISIONS.map((d) => (
          <button key={d.value} onClick={() => decide(d.value)} title={d.help}>{d.label}</button>
        ))}
      </div>
    </Card>
  );
}
