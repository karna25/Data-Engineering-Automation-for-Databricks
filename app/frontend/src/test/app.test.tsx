import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { ApiProvider } from "../api/context";
import { CATALOG, MockApi } from "../api/mock";
import type { MockScenario } from "../api/types";
import { App } from "../App";

function setup(stepMs = 0) {
  const api = new MockApi(stepMs);
  const user = userEvent.setup();
  render(<ApiProvider api={api}><App /></ApiProvider>);
  return { api, user };
}

async function startIntake(user: ReturnType<typeof userEvent.setup>, bundleTitle: string, scenario: MockScenario = "standard") {
  await user.click(screen.getByRole("button", { name: bundleTitle }));
  await user.selectOptions(screen.getByLabelText("Mock scenario"), scenario);
  await user.click(screen.getByRole("button", { name: "Run free intake check" }));
  return screen.findByText("Intake report");
}

async function approve(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByLabelText(/I approve these objects/));
  await user.click(screen.getByRole("button", { name: "Approve and start" }));
}

const objectCard = (id: string) => screen.findByRole("article", { name: `Object ${id}` });

describe("labels and intake", () => {
  it("shows the mock banner and the free-check label", async () => {
    const { user } = setup();
    expect(screen.getByRole("status")).toHaveTextContent("MOCK DATA");
    expect(screen.getByText(/Free check: no Claude or Databricks cost/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: CATALOG.flagship.title }));
    const table = screen.getByRole("table", { name: "Selected files" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + 1 + 4);
    expect(within(table).getByText("claim_lines.csv")).toBeInTheDocument();
  });

  it("does not start a run when files are selected", async () => {
    const { api, user } = setup();
    await user.click(screen.getByRole("button", { name: CATALOG.flagship.title }));
    expect(await api.listRuns()).toHaveLength(0);
  });

  it("reads the flagship single-header layout with N = 2 and four sources", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    expect(screen.getByTestId("n-objects")).toHaveTextContent("2");
    expect(screen.getByTestId("n-sources")).toHaveTextContent("4");
    expect(screen.getByTestId("layout")).toHaveTextContent("Single header row, one mapping sheet for all objects");
  });

  it("reads the alternate grouped layout with five sources and a lookup sheet", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.alternate.title);
    expect(screen.getByTestId("n-sources")).toHaveTextContent("5");
    expect(screen.getByTestId("layout")).toHaveTextContent("Grouped two-row headers, one mapping sheet per object, with a lookup sheet");
  });

  it("offers a distinct development slice for N = 1", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.s01_one_object.title);
    expect(screen.getByTestId("n-objects")).toHaveTextContent("1");
    await user.click(screen.getByLabelText(/I approve these objects/));
    const btn = screen.getByRole("button", { name: "Approve and start" });
    expect(btn).toBeDisabled();
    await user.click(screen.getByLabelText(/one-object development slice/));
    expect(btn).toBeEnabled();
  });

  it("warns and blocks approval outside the POC scope", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.s02_three_objects.title);
    expect(screen.getByRole("alert")).toHaveTextContent("outside the two-object POC scope");
    expect(screen.getByText(/\/Workspace\/Shared\/databricks_automation\/runs\//)).toBeInTheDocument();
    expect(screen.queryByText(/approved_root/)).not.toBeInTheDocument();
    await user.click(screen.getByLabelText(/I approve these objects/));
    expect(screen.getByRole("button", { name: "Approve and start" })).toBeDisabled();
  });

  it("asks the user to confirm objects when N is unresolved", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.s03_no_object_inventory.title);
    expect(screen.getByTestId("n-objects")).toHaveTextContent("unresolved");
    await user.type(screen.getByLabelText("Object IDs"), "O01, O02");
    await user.click(screen.getByRole("button", { name: "Confirm objects" }));
    await waitFor(() => expect(screen.getByTestId("approval-objects")).toHaveTextContent("O01, O02"));
  });

  it("blocks approval when declared files are missing", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.n07_workbook_csv_mismatch.title);
    expect(screen.getByText(/Fix the intake errors/)).toBeInTheDocument();
  });
});

describe("approval and run", () => {
  it("shows no objects or jobs before approval, then four notebook slots after", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.getByRole("button", { name: "Approve and start" })).toBeDisabled();
    await approve(user);
    await objectCard("O01");
    expect(screen.getAllByLabelText(/notebook$/)).toHaveLength(4);
    expect(screen.getByText(/Model budget \(Claude\)|Model spend/)).toBeInTheDocument();
  });

  it("asks a person about a real QA failure, then reports partial success", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    expect(await screen.findByText("O02: QA found a real failure")).toBeInTheDocument();
    expect(within(await objectCard("O01")).getByText("QA passed")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Accept the finding" }));
    expect(await screen.findByText(/Partial success: at least one object passed/)).toBeInTheDocument();
    expect(within(await objectCard("O02")).getByText("QA failed")).toBeInTheDocument();
  });

  it("records a rejected assertion without editing QA", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    expect(await screen.findByText("O02: QA found a real failure")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reject the assertion" }));
    expect(await screen.findByText(/Partial success: at least one object passed/)).toBeInTheDocument();
    expect(within(await objectCard("O02")).getByText("QA failed")).toBeInTheDocument();
  });

  it("keeps a QA error separate from a QA failure in the evidence", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    await user.click(within(await objectCard("O02")).getByRole("link", { name: "Details" }));
    await user.click(await screen.findByRole("tab", { name: "Evidence" }));
    expect(screen.getByText(/QA error: the evidence could not be trusted/)).toBeInTheDocument();
    expect(screen.getByText(/QA failed: an assertion found a real problem/)).toBeInTheDocument();
    expect(screen.getAllByText("no match").length).toBeGreaterThan(0);
  });

  it("shows notebook diffs, the QA input manifest and the tool trace", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    await user.click(within(await objectCard("O02")).getByRole("link", { name: "Details" }));
    await user.click(await screen.findByRole("tab", { name: "Notebooks" }));
    expect(screen.getByLabelText("Notebook revisions").querySelectorAll("li").length).toBeGreaterThanOrEqual(3);
    await user.click(screen.getByRole("tab", { name: "QA input manifest" }));
    expect(screen.getByText(/none \(check passed\)/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Tool trace" }));
    expect(screen.getAllByText(/Decision summary:/).length).toBeGreaterThan(0);
  });

  it("records per-object signoff separately from the technical result", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    await user.click(within(await objectCard("O01")).getByRole("link", { name: "Details" }));
    await user.click(await screen.findByRole("tab", { name: "Signoff" }));
    await user.type(screen.getByLabelText("Signoff comment"), "Looks right");
    await user.click(screen.getByRole("button", { name: "Accept" }));
    await waitFor(async () => expect(within(await objectCard("O01")).getByText("Accepted")).toBeInTheDocument());
    expect(within(await objectCard("O02")).getByText("Pending")).toBeInTheDocument();
  });

  it("requires re-approval when planning changes the scope", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title, "scope_change");
    await approve(user);
    const table = await screen.findByRole("table", { name: "Scope difference" });
    expect(within(table).getByText("O03")).toBeInTheDocument();
    expect(screen.queryByText(/job submitted/)).toBeNull();
    await user.click(screen.getByLabelText("I approve the new scope"));
    await user.click(screen.getByRole("button", { name: "Approve new scope" }));
    await waitFor(() => expect(screen.queryByRole("table", { name: "Scope difference" })).toBeNull());
    expect(await screen.findAllByText(/development job submitted/)).not.toHaveLength(0);
  });

  it("records a clarification answer and continues", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title, "clarification");
    await approve(user);
    expect(await screen.findByText("O02 needs a clarification")).toBeInTheDocument();
    expect(screen.getAllByText(/Rules, row/).length).toBeGreaterThan(0);
    await user.type(screen.getByLabelText("Clarification answer"), "A resubmission is a separate claim.");
    await user.click(screen.getByRole("button", { name: "Record answer" }));
    await waitFor(() => expect(screen.queryByText("O02 needs a clarification")).toBeNull());
    await waitFor(async () => expect(within(await objectCard("O02")).getByText("QA passed")).toBeInTheDocument());
  });

  it("marks the run as cap reached when the job cap stops it", async () => {
    const { user } = setup();
    await startIntake(user, CATALOG.flagship.title, "cap_reached");
    await approve(user);
    expect(await screen.findAllByText("Cap reached")).not.toHaveLength(0);
  });

  it("streams labelled mock events and shows cancellation as pending until confirmed", async () => {
    const { user } = setup(20);
    await startIntake(user, CATALOG.flagship.title);
    await approve(user);
    await screen.findAllByText(/development job submitted/, undefined, { timeout: 3000 });
    const log = screen.getByRole("list", { name: "Event log" });
    expect(within(log).getAllByText("mock").length).toBeGreaterThan(3);
    await user.click(screen.getByRole("button", { name: "Cancel run" }));
    expect(await screen.findByText(/Cancellation pending/)).toBeInTheDocument();
    await act(async () => new Promise((r) => setTimeout(r, 120)));
    await waitFor(() => expect(screen.getAllByText("Cancelled").length).toBeGreaterThan(0));
  });
});

describe("evaluator answer keys stay hidden", () => {
  const src = join(process.cwd(), "src");
  function files(dir: string): string[] {
    return readdirSync(dir).flatMap((f) => {
      const p = join(dir, f);
      return statSync(p).isDirectory() ? (f === "test" ? [] : files(p)) : [p];
    });
  }

  it("never references eval/ or expected outcomes in app code or mock data", () => {
    for (const f of files(src)) {
      const text = readFileSync(f, "utf8");
      expect(text, f).not.toMatch(/eval\/|expected_outcomes|case_outcomes|row_purposes/);
    }
  });

  it("builds mock data only from fixture bundles", () => {
    for (const b of Object.values(CATALOG)) {
      expect(JSON.stringify(b)).not.toMatch(/expected_outcomes|qa_passed|partial_success/);
    }
  });
});
