import { Card } from "../components/ui";
import { NewRunForm } from "../components/NewRunForm";

export function RunsPage() {
  return (
    <div className="stack">
      <Card title="New run">
        <NewRunForm />
      </Card>
      <Card title="How a run works">
        <ol className="plain numbered">
          <li><strong>Free intake check.</strong> The workbook and CSVs are inspected locally; objects are counted. No Claude or Databricks cost.</li>
          <li><strong>One approval.</strong> You approve the objects, schemas, identities and limits. Nothing chargeable happens before this.</li>
          <li><strong>Build and test.</strong> Each object gets a Development notebook and an independently designed QA notebook, run under separate identities.</li>
          <li><strong>Evidence and signoff.</strong> Results come from job states and hash-verified QA evidence. You sign off each object yourself.</li>
        </ol>
      </Card>
    </div>
  );
}
