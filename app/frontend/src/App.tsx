import { useEffect, useState } from "react";
import { useApi } from "./api/context";
import { ModeBanner } from "./components/ModeBanner";
import { Sidebar } from "./components/Sidebar";
import { RunPage } from "./pages/RunPage";
import { RunsPage } from "./pages/RunsPage";
import { useRoute } from "./router";

export function App() {
  const api = useApi();
  const route = useRoute();
  const [synthetic, setSynthetic] = useState(false);
  useEffect(() => {
    api.health().then((h) => setSynthetic(h.databricks.includes("fake") || h.databricks.includes("mock")), () => setSynthetic(false));
  }, [api]);
  return (
    <div className="app">
      <header className="topbar">
        <span className="brand">Data Engineering Automation for Databricks</span>
        <span className="muted">local single-user workspace</span>
      </header>
      <ModeBanner mode={api.mode} synthetic={synthetic} />
      <div className="layout">
        <Sidebar activeRun={route.page === "run" ? route.runId : undefined} tick={route.page === "run" ? 1 : 0} />
        <main>
          {route.page === "runs" ? <RunsPage /> : <RunPage key={route.runId} runId={route.runId} objectId={route.objectId} />}
        </main>
      </div>
    </div>
  );
}
