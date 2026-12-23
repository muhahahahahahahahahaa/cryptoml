import { test } from "node:test";
import assert from "node:assert/strict";
import {
  pairs,
  digits,
  normalize,
  stamp,
  floor,
  readiness,
  envelope,
  active,
  snapshot,
  strategy,
  translate,
  fmt,
} from "../src/lib/core.ts";
import { compute } from "../src/lib/indicators.ts";
test("paper-only envelopes and malformed frames", () => {
  assert.throws(() =>
    envelope({ api_version: 1, paper_only: false, data: {}, as_of: 1 }),
  );
  assert.throws(() => snapshot({ markets: [], health: { state: "READY" } }));
  assert.deepEqual(
    envelope({ api_version: 1, paper_only: true, data: [], as_of: 5 }),
    [],
  );
});
test("precision from filters and SHIB fallback", () => {
  assert.equal(fmt(0.00000711, digits("SHIBUSDT")), "0.00000711");
  assert.equal(digits("BTCUSDT", 0.01), 2);
  assert.equal(fmt(null), "—");
});
const rows = Array.from({ length: 240 }, (_, i) => ({
  open: 10 + i,
  close: 11 + i,
  high: 12 + i,
  low: 9 + i,
  volume: 3,
  time: floor + 60000 * i,
  end: floor + 60000 * (i + 1),
}));
test("closed timeline and timestamp boundaries", () => {
  assert.deepEqual(
    normalize([
      rows[1],
      rows[0],
      rows[0],
      { ...rows[2], time: floor - 60000 },
      { ...rows[3], low: 999 },
    ]),
    rows.slice(0, 2),
  );
  assert.match(stamp(floor), /00:00:00/);
  assert.match(stamp(floor, "Asia\/Ulaanbaatar"), /08:00:00/);
});
test("no readiness from reachable API or partial coverage", () => {
  const h = {
    state: "READY",
    fresh: true,
    connected: true,
    progress: {},
    heartbeat: 100,
    offset_ms: 0,
  };
  assert.equal(readiness(h), false);
  h.progress = Object.fromEntries(pairs.map((k) => [k, { ready: true }]));
  assert.equal(readiness(h), true);
  const r = { decision: "LONG", active: true, entry_valid_until: 101 };
  assert.equal(active(r, h), true);
  assert.equal(active(r, { ...h, connected: false }), false);
  assert.equal(active(r, { ...h, heartbeat: 102 }), false);
  assert.equal(active(r, { ...h, state: "WARMING_UP" }), false);
  assert.equal(active(r, undefined), false);
});
test("isolated account strategies, zero trades and translation", () => {
  assert.equal(strategy({ entry: "E1", policy: "P15" }), "E1 + P15");
  assert.equal(strategy({ entry: "E3", policy: "P00" }), "E3 + P00");
  assert.equal(fmt(0 / 0), "—");
  assert.equal(translate("Dashboard", "mn"), "Хяналтын самбар");
});
test("indicators have causal prefixes and full warmup", () => {
  for (const k of [
    "EMA 200",
    "MACD",
    "RSI",
    "ADX",
    "SMA 20",
    "Supertrend",
    "Bollinger",
    "ATR",
    "OBV",
    "CMF",
    "Volume Delta",
  ]) {
    const a = compute(rows, k)[0];
    assert.deepEqual(a.slice(0, 160), compute(rows.slice(0, 160), k)[0]);
  }
  assert.ok(Number.isNaN(compute(rows, "EMA 200")[0][198]));
  assert.equal(compute(rows, "SMA 20")[0][19], 20.5);
});
