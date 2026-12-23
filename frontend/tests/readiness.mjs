import { chromium } from "playwright";
import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
import path from "node:path";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../../", import.meta.url));
const cwd = path.join(root, "reports/live_readiness_audit/ui");
const test = spawn(
  process.execPath,
  ["node_modules/next/dist/bin/next", "start", "-H", "127.0.0.1", "-p", "3199"],
  { cwd, windowsHide: true, stdio: "inherit" },
);
const url = "http://127.0.0.1:3199/health";
let browser;
try {
  for (let i = 0; i < 50; i++) {
    if (test.exitCode !== null) throw Error("isolated server unavailable");
    try {
      if ((await fetch(url)).ok) break;
    } catch {}
    await new Promise((r) => setTimeout(r, 400));
  }
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const p = await browser.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.route("**/archive?**", (r) =>
    r.continue({ url: r.request().url().replace("3199", "3105") }),
  );
  await p.route("**/api/paper/health", async (r) => {
    const body = execFileSync(
      path.join(root, "backend/.venv/Scripts/python.exe"),
      [
        "-B",
        "-c",
        "import json;from backend.routes.paper_v1 import read;print(json.dumps(read('health')))",
      ],
      { cwd: root, windowsHide: true },
    );
    await r.fulfill({ contentType: "application/json", body });
  });
  await p.goto(url);
  const panel = p.getByTestId("readiness");
  await panel.waitFor();
  assert.match(await panel.innerText(), /M0 · 184/);
  assert.match(await panel.innerText(), /M3 · 187/);
  assert.match(await panel.innerText(), /tf4h_support_1/);
  await p.getByLabel("Readiness model").selectOption("M3");
  await panel.getByRole("checkbox").uncheck();
  assert.equal(
    await panel.locator("table").last().locator("tbody tr").count(),
    187,
  );
  await panel.getByRole("checkbox").check();
  await p.evaluate(() =>
    localStorage.setItem("cryptoml.v1", JSON.stringify({ lang: "mn" })),
  );
  await p.reload();
  await p.getByText("Бэлэн байдлын аудит", { exact: false }).waitFor();
  await p.setViewportSize({ width: 390, height: 844 });
  assert.equal(
    await p.evaluate(() => document.documentElement.scrollWidth),
    390,
  );
  await p.setViewportSize({ width: 1366, height: 768 });
  await panel.screenshot({ path: path.join(cwd, "../health-mn.png") });
  assert.deepEqual(errors, []);
  console.log(
    "EN/MN, 187 inputs, filters, narrow viewport and integration passed",
  );
} finally {
  await browser?.close();
  test.kill();
}
