import { test } from "node:test";
import assert from "node:assert/strict";
import { pairs, intervals, floor, normalize } from "../src/lib/core.ts";
const url = (process.env.TEST_URL || "http://127.0.0.1:3105") + "/archive?";
test("archive rejects other paths, intervals, locked windows and writes", async () => {
  for (const q of [
    "s=ABC",
    "s=../foo",
    "f=2m",
    "f=constructor",
    "before=" + (floor - 1),
  ])
    assert.equal((await fetch(url + q)).status, 400);
  assert.equal((await fetch(url, { method: "POST" })).status, 405);
});
test("archive bounded ordered and no invented minutes", async () => {
  for (const f of Object.keys(intervals)) {
    const r = await fetch(url + "s=BTCUSDT&f=" + f);
    assert.equal(r.status, 200);
    const { bars } = await r.json();
    assert.ok(bars.length <= 401);
    assert.deepEqual(normalize(bars), bars);
    assert.ok(bars.slice(0, -1).every((b) => !b.partial));
    if (f === "15m") {
      const older = await (
        await fetch(url + "s=BTCUSDT&f=15m&before=" + bars[0].time)
      ).json();
      assert.ok(older.bars.every((b) => b.end <= bars[0].time));
    }
  }
});
test("metadata and development strategy mapping", async () => {
  const stats = await (await fetch(url + "kind=stats")).json();
  for (const s of pairs) assert.ok(stats[s].tick > 0);
  const { study } = await (await fetch(url + "kind=ledger")).json();
  for (const [key, sl, tp, hold, cap] of [
    ["P15", 2, 3, 360, 0.15],
    ["P10", 2, 2, 360, 0],
    ["P06", 1.5, 3, 360, 0],
    ["P00", 1.5, 2, 240, 0],
  ]) {
    const p = study.find((v) => v.entry === "E3" && v.policy === key);
    assert.deepEqual([p.sl, p.tp, p.hold, p.cap], [sl, tp, hold, cap]);
  }
});
