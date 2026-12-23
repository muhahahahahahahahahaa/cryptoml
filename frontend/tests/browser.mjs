import { chromium } from "playwright";
import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
const browser = await chromium.launch({ channel: "chrome", headless: true });
const page = await browser.newPage({ viewport: { width: 1536, height: 864 } });
const url = process.env.TEST_URL || "http://127.0.0.1:3105";
const errors = [];
page.on("pageerror", (e) => {
  errors.push(e.message);
  console.error(e);
});
page.on("console", (v) => {
  if (v.type() === "error") console.error(v.text().slice(0, 240));
});
page.on("response", (r) => {
  if (r.status() >= 400) console.error(r.status(), r.url());
});
mkdirSync("screenshots", { recursive: true });
const screenshot = async (name) => {
  if (["dashboard", "terminal", "mobile", "mobile-trade"].includes(name)) {
    if (name==="dashboard"||name==="mobile") await page.waitForSelector(".spark");
    await page.waitForFunction(() =>
      document.querySelector(".legend")?.textContent.includes("EMA"),
    );
    await page.waitForTimeout(650);
  }
  await page.screenshot({
    path: "screenshots/" + name + ".png",
    fullPage: true,
  });
};
const wait = (ms) => page.waitForTimeout(ms);
async function visit(k) {
  await page.goto(url + "/" + k, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("header");
  await page.waitForFunction(
    () => document.querySelector("header")?.textContent.includes("Stream"),
    null,
    { timeout: 20000 },
  );
  if (k === "models")
    await page
      .getByText(/Aged model/)
      .first()
      .waitFor();
  if (k === "strategies")
    await page.getByText("Expanding", { exact: false }).first().waitFor();
  await wait(1200);
  const size = await page.evaluate(() => [
    innerWidth,
    document.documentElement.scrollWidth,
  ]);
  console.log(
    k,
    size,
    await page
      .locator("main")
      .innerText()
      .then((t) => t.slice(0, 110)),
  );
  assert.equal(...size);
}
try {
  await visit("");
  await page.waitForSelector(".canvas canvas");
  await page.waitForFunction(() =>
    document.querySelector(".legend")?.textContent.includes("EMA"),
  );
  await wait(1200);
  await screenshot("dashboard");
  await page.getByLabel("Paper account").selectOption("2");
  await page.getByTitle("Collapse navigation").click();
  assert(await page.locator(".mini").count());
  await page.locator("nav .collapse").click();
  await page.locator("button.find").click();
  await page.locator(".drawer .pick").nth(1).click();
  await page.waitForFunction(() =>
    document.querySelector(".graphTitle")?.textContent.includes("ETH"),
  );
  await visit("trade/BTCUSDT");
  await page.waitForSelector(".canvas canvas");
  await page.getByRole("button", { name: "1h", exact: true }).click();
  await page.waitForFunction(() =>
    document.querySelector(".legend")?.textContent.includes("EMA"),
  );
  await page.getByTitle("Indicators").click();
  await page.getByLabel("RSI", { exact: true }).check();
  await page.getByText("Done", { exact: true }).click();
  await wait(800);
  const box = await page.locator(".surface").boundingBox();
  const x = box.x + box.width * 0.4,
    y = box.y + box.height * 0.32;
  await page.mouse.move(x, y);
  await page.mouse.wheel(0, -150);
  await wait(300);
  await page.mouse.down();
  await page.mouse.move(x + 100, y, { steps: 10 });
  await page.mouse.up();
  await page.getByTitle("Trend", { exact: true }).click();
  await page.mouse.click(x, y);
  await page.mouse.click(x + 100, y - 40);
  await wait(300);
  assert.equal(await page.locator("svg.draw g").count(), 1);
  await page.getByTitle("Undo").click();
  await page.mouse.move(0, 0);
  await wait(300);
  await screenshot("terminal");
  for (const k of [
    "markets",
    "signals",
    "analysis",
    "models",
    "paper",
    "paper/2",
    "positions",
    "history",
    "performance",
    "strategies",
    "health",
    "settings",
  ]) {
    await visit(k);
    if (k === "history")
      assert(
        (await page.locator("main").innerText()).includes(
          "No completed trades",
        ),
      );
    if (k === "health") assert((await page.locator("progress").count()) >= 28);
    if (["signals", "health", "paper"].includes(k)) await screenshot(k);
  }
  await page.getByLabel("Language").selectOption("mn");
  await page.reload();
  await page.waitForSelector("html[lang=mn]");
  await page.getByLabel("Language").selectOption("en");
  await wait(500);
  for (const width of [1920, 1366, 1280, 820, 390, 375]) {
    await page.setViewportSize({ width, height: width >= 1280 ? 768 : 844 });
    await visit("");
    if (width === 390) {
      await screenshot("mobile");
      await page.getByLabel("Toggle sidebar").click();
      await page.locator('nav a[href="/signals"]').click();
      await page.waitForURL("**/signals");
    }
    if (width === 375) {
      await visit("trade/SHIBUSDT");
      await wait(800);
      await screenshot("mobile-trade");
    }
  }
  await page.context().setOffline(true);
  await wait(17500);
  assert.match(
    await page.locator("body").textContent(),
    /DISCONNECTED|Offline/,
  );
  await page.context().setOffline(false);
  await page.waitForFunction(
    () => document.querySelector("header")?.textContent.includes("Stream"),
    null,
    { timeout: 50000 },
  );
  assert.deepEqual(errors, []);
  console.log("Browser checks passed");
} finally {
  await browser.close();
}
