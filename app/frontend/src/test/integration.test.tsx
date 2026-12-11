// @vitest-environment-options {"url": "http://127.0.0.1:5173/"}
/**
 * The real UI against the real local backend (fake Databricks workspace, no Claude). Starts the backend on a free
 * port with a throwaway data folder, so it never touches local_runs/ or .env.
 */
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { spawn, type ChildProcess } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, readdirSync, rmSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { ApiProvider } from "../api/context";
import { HttpApi } from "../api/http";
import { App } from "../App";
import { FetchEventSource } from "./sse";

const REPO = join(process.cwd(), "..", "..");
const PYTHON = join(REPO, ".venv", "bin", "python");
const available = existsSync(PYTHON);

let proc: ChildProcess | null = null;
let base = "";
let dataDir = "";

function freePort(): Promise<number> {
  return new Promise((resolve) => {
    const srv = createServer();
    srv.listen(0, "127.0.0.1", () => {
      const port = (srv.address() as { port: number }).port;
      srv.close(() => resolve(port));
    });
  });
}

beforeAll(async () => {
  if (!available) return;
  const port = await freePort();
  base = `http://127.0.0.1:${port}`;
  dataDir = mkdtempSync(join(tmpdir(), "dbxauto-ui-"));
  proc = spawn(PYTHON, ["-m", "uvicorn", "dbxauto.api:create_app", "--factory", "--host", "127.0.0.1", "--port", String(port)], {
    cwd: REPO, env: { ...process.env, PYTHONPATH: join(REPO, "app", "backend"), DBXAUTO_DATA_DIR: dataDir }, stdio: "ignore",
  });
  for (let i = 0; i < 100; i++) {
    try {
      if ((await fetch(`${base}/api/health`)).ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 100));
  }
  throw new Error("backend did not start");
}, 20000);

afterAll(() => {
  proc?.kill();
  if (dataDir) rmSync(dataDir, { recursive: true, force: true });
});

function fixture(dir: string): { workbook: File; files: File[] } {
  const path = join(REPO, "sample-data", dir);
  const file = (name: string, type: string) => new File([readFileSync(join(path, name))], name, { type });
  return {
    workbook: file("domd.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    files: readdirSync(path).filter((n) => n.endsWith(".csv")).sort().map((n) => file(n, "text/csv")),
  };
}

describe.skipIf(!available)("UI against the local backend", () => {
  it("runs intake, approval, the safe start, test events, re-approval and cancel", async () => {
    const api = new HttpApi(base, fetch, (url) => new FetchEventSource(url) as unknown as EventSource);
    const user = userEvent.setup();
    render(<ApiProvider api={api}><App /></ApiProvider>);
    expect(await screen.findByText(/SYNTHETIC WORKSPACE/)).toBeInTheDocument();

    const f = fixture("flagship");
    await user.upload(screen.getByLabelText("DOMD workbook"), f.workbook);
    await user.upload(screen.getByLabelText("Source files"), f.files);
    await user.click(screen.getByRole("button", { name: "Run free intake check" }));
    await screen.findByText("Intake report", {}, { timeout: 10000 });
    expect(screen.getByTestId("n-objects")).toHaveTextContent("2");
    expect(screen.getByTestId("n-sources")).toHaveTextContent("4");

    await user.click(screen.getByLabelText(/I approve these objects/));
    await user.click(screen.getByRole("button", { name: "Approve" }));
    await user.click(await screen.findByRole("button", { name: "Run safe checks" }));
    const waiting = await screen.findByText("Waiting for the agent workflow", {}, { timeout: 10000 });
    const card = waiting.closest("section")!;
    expect(within(card).getByText(/no Development, QA or job step has started/)).toBeInTheDocument();
    const steps = await within(card).findByRole("list", { name: "Safe start steps" }, { timeout: 10000 });
    await waitFor(() => expect(within(steps).getAllByRole("listitem")).toHaveLength(4));
    expect(within(steps).getAllByText("MOCK")).toHaveLength(3);
    expect(screen.getByLabelText("Adapter status")).toHaveTextContent("NOT_CONFIGURED");

    // Clarification through a labelled test event.
    await user.click(screen.getByText(/Try the clarification and scope-change screens/));
    await user.click(screen.getByRole("button", { name: "Ask a test clarification" }));
    const q = await screen.findByText(/needs a clarification/, {}, { timeout: 10000 });
    const qCard = q.closest("section")!;
    expect(within(qCard).getByText(/\[TEST EVENT\]/)).toBeInTheDocument();
    await user.type(within(qCard).getByLabelText("Clarification answer"), "Use the encounter date.");
    await user.click(within(qCard).getByRole("button", { name: "Record answer" }));
    await waitFor(() => expect(screen.queryByText(/needs a clarification/)).not.toBeInTheDocument(), { timeout: 10000 });
    await waitFor(() => expect(screen.getAllByText("TEST EVENT").length).toBeGreaterThan(1));

    // Scope change, re-approval and a second safe start that repeats nothing.
    await user.click(screen.getByRole("button", { name: "Send a test scope change" }));
    const scope = await screen.findByText("Scope changed: approval needed again", {}, { timeout: 10000 });
    const scopeCard = scope.closest("section")!;
    await user.click(within(scopeCard).getByLabelText("I approve the new scope"));
    await user.click(within(scopeCard).getByRole("button", { name: "Approve new scope" }));
    await user.click(await screen.findByRole("button", { name: "Run safe checks" }, { timeout: 10000 }));
    await screen.findByText("Waiting for the agent workflow", {}, { timeout: 10000 });
    const runId = window.location.hash.split("/")[2];
    const history = await api.history(runId);
    expect(history.approvals.map((a) => a.kind)).toEqual(["approval", "reapproval"]);
    expect(await api.jobs(runId)).toEqual([]);
    expect(await api.modelCalls(runId)).toEqual([]);

    await user.click(screen.getByRole("button", { name: "Cancel run" }));
    // The note moves from the live control to the terminal header when the run ends, so query it again each time.
    await waitFor(() => expect(screen.getByText(/no cancel request was sent/)).toBeInTheDocument(), { timeout: 10000 });
    await waitFor(async () => expect((await api.getRun(runId)).status).toBe("cancelled"));
  }, 60000);
});
