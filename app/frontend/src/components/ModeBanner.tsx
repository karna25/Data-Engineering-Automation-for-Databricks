export function ModeBanner({ mode, synthetic }: { mode: "mock" | "http"; synthetic?: boolean }) {
  if (mode === "mock") {
    return (
      <div className="banner banner-mock" role="status">
        <strong>MOCK DATA.</strong> This screen runs on invented events in your browser. Nothing is sent to the backend or Databricks,
        and no result here is real.
      </div>
    );
  }
  if (synthetic) {
    return (
      <div className="banner banner-synthetic" role="status">
        <strong>SYNTHETIC WORKSPACE.</strong> The backend is using its built-in fake Databricks workspace. Jobs, tables and evidence are
        simulated; nothing ran on Databricks.
      </div>
    );
  }
  return null;
}
