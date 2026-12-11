// Browser smoke test: the built UI (vite preview, which proxies /api) against the local backend with its fake
// workspace. Prints a text trace labelled by provenance and writes screenshots to the folder given as argv[2].
// Start both servers first: the backend on 127.0.0.1:8000 and `npx vite preview` on 127.0.0.1:5173.
import { readdirSync } from "node:fs";
import { join, resolve } from "node:path";
import { createRequire } from "node:module";

// Playwright is not a project dependency; the machine running the smoke test provides it.
const { chromium } = createRequire(import.meta.url)("playwright");

const out = resolve(process.argv[2] ?? "smoke-output");
const repo = resolve(process.cwd(), "..", "..");
const fixtures = join(repo, "sample-data", "flagship");
const ui = "http://127.0.0.1:5173/";
const log = (...a) => console.log(...a);

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1400, height: 1000 }, deviceScaleFactor: 1 });
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
page.on("pageerror", (e) => errors.push(String(e)));

await page.goto(ui);
await page.getByText("SYNTHETIC WORKSPACE").waitFor();
log("[ui] banner: SYNTHETIC WORKSPACE (backend fake Databricks)");
await page.getByLabel("DOMD workbook").setInputFiles(join(fixtures, "domd.xlsx"));
await page.getByLabel("Source files").setInputFiles(readdirSync(fixtures).filter((f) => f.endsWith(".csv")).sort().map((f) => join(fixtures, f)));
await page.getByRole("button", { name: "Run free intake check" }).click();
await page.getByText("Intake report").waitFor();
log(`[local] intake: N = ${await page.getByTestId("n-objects").innerText()}, sources = ${await page.getByTestId("n-sources").innerText()}`);
await page.screenshot({ path: join(out, "1-intake.png"), fullPage: true });

await page.getByLabel(/I approve these objects/).check();
await page.getByRole("button", { name: "Approve", exact: true }).click();
await page.getByRole("button", { name: "Run safe checks" }).click();
await page.getByText("Waiting for the agent workflow").first().waitFor();
await page.getByRole("list", { name: "Safe start steps" }).locator("li").nth(3).waitFor();
for (const li of await page.getByRole("list", { name: "Safe start steps" }).locator("li").all()) log(`[start] ${(await li.innerText()).replace(/\s+/g, " ")}`);
await page.screenshot({ path: join(out, "2-awaiting-agent-workflow.png"), fullPage: true });

await page.getByText(/Try the clarification and scope-change screens/).click();
await page.getByRole("button", { name: "Ask a test clarification" }).click();
await page.getByText(/needs a clarification/).waitFor();
log("[test] clarification panel shown for a labelled test event");
await page.screenshot({ path: join(out, "3-test-clarification.png"), fullPage: true });
await page.getByLabel("Clarification answer").fill("Use the encounter date.");
await page.getByRole("button", { name: "Record answer" }).click();
await page.getByText(/needs a clarification/).waitFor({ state: "detached" });

await page.getByRole("button", { name: "Cancel run" }).click();
await page.locator(".cancel-note").first().waitFor();
log("[local] cancel: " + (await page.locator(".cancel-note").first().innerText()));
// The timeline arrives over Server-Sent Events; wait for the final status change to be streamed.
await page.getByRole("list", { name: "Event log" }).getByText(/Cancelling → Cancelled/).waitFor();

for (const li of (await page.getByRole("list", { name: "Event log" }).locator("li").all()).reverse()) {
  log(`[event] ${(await li.innerText()).replace(/\s+/g, " ")}`);
}
await page.screenshot({ path: join(out, "4-cancelled.png"), fullPage: true });
log(`[ui] console errors: ${errors.length}`);
await browser.close();
process.exit(errors.length ? 1 : 0);
