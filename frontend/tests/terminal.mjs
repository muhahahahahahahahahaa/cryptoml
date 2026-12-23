import { chromium } from "playwright";
import assert from "node:assert/strict";
const b = await chromium.launch({ channel: "chrome", headless: true });
try {
  const p = await b.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const url = process.env.TEST_URL || "http://127.0.0.1:3105";
  await p.goto(url + "/trade/BTCUSDT");
  await p.waitForFunction(() =>
    document.querySelector(".legend")?.innerText.includes("EMA"),
  );
  for (const [width, height] of [
    [1920, 1080],
    [1536, 864],
    [1366, 768],
    [1280, 720],
    [820, 1024],
    [390, 844],
    [375, 812],
  ]) {
    await p.setViewportSize({ width, height });
    await p.waitForTimeout(300);
    assert.equal(
      await p.evaluate(() => document.documentElement.scrollWidth),
      width,
    );
    console.log(width, height, await p.locator(".canvas").boundingBox());
  }
  await p.setViewportSize({ width: 1366, height: 768 });
  await p.getByRole("button", { name: "Earlier" }).click();
  await p.waitForFunction(
    () =>
      parseInt(document.querySelector(".graph .foot").innerText.split("·")[2]) >
      401,
  );
  await p.getByTitle("Indicators").click();
  for (const n of ["S/R", "Patterns", "Structure", "MACD", "Volume Delta"])
    await p.getByLabel(n, { exact: true }).check();
  await p.getByText("Done", { exact: true }).click();
  await p.waitForTimeout(700);
  await p.getByTitle("Horizontal").click();
  await p.locator(".draw").click({ position: { x: 150, y: 100 } });
  await p.reload();
  await p.waitForSelector(".draw circle");
  await p.getByRole("button", { name: "1m", exact: true }).click();
  await p.waitForFunction(() =>
    document.querySelector(".legend")?.textContent.includes("EMA"),
  );
  await p.waitForTimeout(3000);
  assert.deepEqual(errors, []);
  console.log("Responsive terminal and drawing persistence passed");
} finally {
  await b.close();
}
