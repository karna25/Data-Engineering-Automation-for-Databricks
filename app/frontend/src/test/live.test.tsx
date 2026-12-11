import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { ApiProvider } from "../api/context";
import type { Api } from "../api/types";
import { ApprovalPanel, needsLiveAuthorization } from "../components/ApprovalPanel";
import type { AppConfig, IntakeReport, RunSummary } from "../types";

const BASE: AppConfig = {
  catalog: "poc_dev", workspace_root: "/Workspace/Shared/databricks_automation/runs",
  caps: { max_notebook_jobs: "14", max_output_tokens_per_request: "15000" },
  identities: { orchestrator: "o", development: "d", qa: "q" }, databricks_mode: "live",
};
const RUN = { run_id: "r20261211abcd", status: "intake_complete", scope: "in_scope", objects: [] } as unknown as RunSummary;
const INTAKE = { findings: [], objects: [{ object_id: "O01" }, { object_id: "O02" }] } as unknown as IntakeReport;

function setup(config: AppConfig) {
  const approve = vi.fn().mockResolvedValue({});
  const api = { mode: "http", config: () => Promise.resolve(config), approve } as unknown as Api;
  render(<ApiProvider api={api}><ApprovalPanel run={RUN} intake={INTAKE} onDone={() => {}} /></ApiProvider>);
  return { approve, user: userEvent.setup() };
}

describe("live authorization", () => {
  it("is needed only when the backend would act for real", () => {
    expect(needsLiveAuthorization(null)).toBe(false);
    expect(needsLiveAuthorization({ ...BASE, live_execution: { databricks: false, paid_claude: false } })).toBe(false);
    expect(needsLiveAuthorization({ ...BASE, live_execution: { databricks: true, paid_claude: false } })).toBe(true);
  });

  it("blocks approval until this run is explicitly authorized, then sends the authorization", async () => {
    const { approve, user } = setup({ ...BASE, live_execution: { databricks: true, paid_claude: true } });
    await waitFor(() => expect(screen.getByTestId("live-authorization")).toBeInTheDocument());
    expect(screen.getByTestId("live-authorization")).toHaveTextContent("billable serverless jobs");
    expect(screen.getByTestId("live-authorization")).not.toHaveTextContent("$");
    await user.click(screen.getByLabelText(/I approve these objects/));
    const button = screen.getByRole("button", { name: "Approve" });
    expect(button).toBeDisabled();
    await user.click(screen.getByLabelText(/I authorize live execution for run/));
    expect(button).toBeEnabled();
    await user.click(button);
    expect(approve).toHaveBeenCalledWith("r20261211abcd", expect.objectContaining({ authorize_live: true, acknowledge_caps: true }));
  });

  it("shows no live section with the fake workspace", async () => {
    setup({ ...BASE, databricks_mode: "fake", live_execution: { databricks: false, paid_claude: false } });
    await waitFor(() => expect(screen.getByText(/poc_dev/)).toBeInTheDocument());
    expect(screen.queryByTestId("live-authorization")).not.toBeInTheDocument();
  });
});
