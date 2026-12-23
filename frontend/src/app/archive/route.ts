import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pairs, intervals, floor, Bar } from "@/lib/core";
type Row = { t: number; data: string; key: string; n: number };
type DB = {
  prepare: (s: string) => { all: (...v: (string | number)[]) => Row[] };
  close: () => void;
};
const root = resolve(process.cwd(), "..");
function open() {
  const lib = process.getBuiltinModule("node:sqlite") as unknown as {
    DatabaseSync: new (name: string, options: { readOnly: boolean }) => DB;
  };
  return new lib.DatabaseSync(resolve(root, "data/live/paper.sqlite"), {
    readOnly: true,
  });
}
function period(t: number, f: string) {
  const d = new Date(t),
    step = intervals[f] * 60000,
    o = f === "1w" ? 4 * 86400000 : 0;
  const start =
    f === "1M"
      ? Date.UTC(d.getUTCFullYear(), d.getUTCMonth())
      : Math.floor((t - o) / step) * step + o;
  return [
    start,
    f === "1M"
      ? Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1)
      : start + step,
  ];
}
function research() {
  const lines = readFileSync(
    resolve(
      root,
      "reports/exit_research_v2/full/combined_policy_leaderboard.csv",
    ),
    "utf8",
  )
    .trim()
    .split(/\r?\n/);
  const cols = lines.shift()!.split(",");
  return lines
    .map((l) => {
      const v = l.split(",");
      return Object.fromEntries(
        "entry policy cost_scale latency total sl tp hold cap trades win"
          .split(" ")
          .map((k) => [
            k,
            ["entry", "policy"].includes(k)
              ? v[cols.indexOf(k)]
              : Number(v[cols.indexOf(k)]),
          ]),
      );
    })
    .filter(
      (r) =>
        r.cost_scale === 1 &&
        r.latency === 1 &&
        ["E1", "E3"].includes(String(r.entry)) &&
        ["P15", "P00", "P10", "P06"].includes(String(r.policy)),
    );
}
export async function GET(req: Request) {
  const p = new URL(req.url).searchParams,
    s = p.get("s") || "BTCUSDT",
    f = p.get("f") || "15m";
  if (!pairs.includes(s) || !Object.hasOwn(intervals, f))
    return new Response(null, { status: 400 });
  let db: DB | undefined;
  try {
    db = open();
    const query = (sql: string, ...args: (number | string)[]) =>
      db!.prepare(sql).all(...args);
    const kv = (k: string) =>
      JSON.parse(
        query("select v as data from kv where k=?", k)[0]?.data || "{}",
      );
    const kind = p.get("kind");
    if (kind === "ledger") {
      const rows = (name: string, n: number) =>
        query(
          "select data from events where kind=? order by t desc limit ?",
          name,
          n,
        ).map((r) => JSON.parse(r.data));
      let study: ReturnType<typeof research> = [];
      try {
        study = research();
      } catch {}
      const daily = query(
        "select max(t) as t,data from events where kind='equity' and t>=? group by key, t/86400000 order by max(t) desc limit 2196",
        floor,
      )
        .reverse()
        .map((r) => {
          const v = JSON.parse(r.data);
          return { t: r.t, id: v.id, equity: v.equity };
        });
      return Response.json({
        daily,
        mode: kv("mode"),
        study,
        equity: rows("equity", 9000).reverse(),
        trades: rows("trades", 5000),
        counts: Object.fromEntries(
          query(
            "select substr(key,1,2) as key,count(*) as n from events where kind='predictions' group by 1",
          ).map((r) => [r.key, r.n]),
        ),
      });
    }
    if (kind === "stats") {
      const rules = kv("filters");
      return Response.json(
        Object.fromEntries(
          pairs.map((sym) => {
            const a = query(
              "select t,data from bars where s=? and t>=? order by t desc limit 1440",
              sym,
              floor,
            )
              .reverse()
              .map((r) => JSON.parse(r.data));
            const end = a.at(-1)?.close_time + 1;
            return [
              sym,
              {
                tick: rules[sym]?.tick,
                end,
                points: a.filter((_, i) => i % 30 === 0).map((r) => r.close),
                ...(a.length === 1440 && end - a[0].open_time === 86400000
                  ? {
                      change: 100 * (a.at(-1).close / a[0].open - 1),
                      high: Math.max(...a.map((r) => r.high)),
                      low: Math.min(...a.map((r) => r.low)),
                      volume: a.reduce((n, r) => n + r.volume, 0),
                      quote: a.reduce((n, r) => n + r.quote_asset_volume, 0),
                    }
                  : {}),
              },
            ];
          }),
        ),
      );
    }
    const before = Number(p.get("before") || Date.now() + 120000);
    if (!Number.isSafeInteger(before) || before < floor)
      return new Response(null, { status: 400 });
    const step = intervals[f];
    const max = Math.min(90000, (p.has("tail") ? 3 : 401) * step);
    const rows = query(
      "select t,data from bars where s=? and t>=? and t<? order by t desc limit ?",
      s,
      floor,
      before,
      max,
    ).reverse();
    const result: Bar[] = [];
    let b: Bar | undefined,
      last = 0;
    for (const r of rows) {
      const [time, end] = period(r.t, f),
        a = JSON.parse(r.data);
      if (!b || time !== b.time) {
        b = undefined;
        if (r.t !== time) continue;
        b = {
          time,
          end,
          open: a.open,
          high: a.high,
          low: a.low,
          close: a.close,
          volume: 0,
        };
      } else if (r.t !== last + 60000) {
        b = undefined;
        continue;
      }
      last = r.t;
      b.high = Math.max(b.high, a.high);
      b.low = Math.min(b.low, a.low);
      b.close = a.close;
      b.volume += a.volume;
      b.delta = (b.delta ?? 0) + 2 * a.taker_buy_volume - a.volume;
      if (last + 60000 === end) result.push(b);
      else if (r === rows.at(-1) && !p.has("before"))
        result.push({ ...b, partial: true });
    }
    const observations =
      f === "15m" && result.length
        ? query(
            "select t,data from events where kind='features' and key=? and t>=? and t<? order by t limit 402",
            s,
            result[0].time,
            before,
          ).map((r) => {
            const d = JSON.parse(r.data);
            return {
              t: r.t,
              patterns: Object.entries(d)
                .filter(
                  ([, v], i) =>
                    v === 1 && ((i >= 50 && i < 75) || (i >= 197 && i < 217)),
                )
                .map(([k]) => k),
              structure: Object.entries(d)
                .filter(([, v], i) => v === 1 && i >= 75 && i < 87)
                .map(([k]) => k),
              levels: [1, 2, 3].flatMap((i) => [
                d["support_" + i],
                d["resistance_" + i],
              ]),
              width: [d.support_zone_width, d.resistance_zone_width],
            };
          })
        : [];
    return Response.json({
      bars: result,
      observations,
      until: last + 60000,
      more: rows.length === max && rows[0].t > floor,
    });
  } catch {
    return Response.json(
      { error: "Local Spot archive unavailable" },
      { status: 503 },
    );
  } finally {
    db?.close();
  }
}
