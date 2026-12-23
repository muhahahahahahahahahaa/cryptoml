"use client";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  ColorType,
  UTCTimestamp,
  createSeriesMarkers,
  SeriesMarker,
  Time,
} from "lightweight-charts";
import { useEffect, useState, useRef, useMemo } from "react";
import {
  Maximize2,
  RotateCcw,
  SlidersHorizontal,
  Undo2,
  Trash2,
  Minus,
  TrendingUp,
  Square,
  Ruler,
  ChartNoAxesGantt,
  Scale,
  Expand,
  MousePointer2,
} from "lucide-react";
import { Bar, intervals, normalize, digits } from "./lib/core";
import { useUI, set, useStore } from "./lib/store";
import { overlays, oscillators, extra, compute } from "./lib/indicators";
import { Pair } from "./ui";
const tools = [
  MousePointer2,
  Minus,
  TrendingUp,
  Square,
  ChartNoAxesGantt,
  Ruler,
  Scale,
];
const labels = [
  "Cursor",
  "Horizontal",
  "Trend",
  "Rectangle",
  "Fibonacci",
  "Measure",
  "Risk / reward",
];
type Observation = {
  t: number;
  patterns: string[];
  structure: string[];
  levels: (number | null)[];
  width: (number | null)[];
};
type Point = [number, number];
type Shape = { id: number; tool: number; points: Point[] };
const utc = (ms: number) => Math.floor(ms / 1000) as UTCTimestamp;
function mount(
  el: HTMLDivElement,
  precision: number,
  up: string,
  down: string,
) {
  const chart = createChart(el, {
    autoSize: true,
    layout: {
      background: { type: ColorType.Solid, color: "transparent" },
      textColor: "#8999b3",
      fontFamily: "Arial",
      fontSize: 11,
      panes: { separatorColor: "#334155", enableResize: true },
    },
    grid: {
      vertLines: { color: "#8396af11" },
      horzLines: { color: "#8396af19" },
    },
    timeScale: { timeVisible: true, borderVisible: false, rightOffset: 4 },
    rightPriceScale: { borderVisible: false },
    localization: { locale: "en-GB" },
  });
  const series = chart.addSeries(CandlestickSeries, {
    upColor: up,
    downColor: down,
    wickUpColor: up,
    wickDownColor: down,
    borderVisible: false,
    priceFormat: { type: "price", precision, minMove: 10 ** -precision },
  });
  const volume = chart.addSeries(HistogramSeries, {
    priceScaleId: "v",
    priceFormat: { type: "volume" },
    lastValueVisible: false,
    priceLineVisible: false,
  });
  volume.priceScale().applyOptions({ scaleMargins: { top: 0.84, bottom: 0 } });
  series
    .priceScale()
    .applyOptions({ scaleMargins: { top: 0.07, bottom: 0.21 } });
  return {
    chart,
    series,
    volume,
    markers: createSeriesMarkers(series),
    first: true,
  };
}
export default function Chart({
  s,
  full = false,
}: {
  s: string;
  full?: boolean;
}) {
  const { p } = useUI();
  return <Graph key={s + p.frame} s={s} full={full} />;
}
function Graph({ s, full }: { s: string; full: boolean }) {
  const { p, t, n, price } = useUI(),
    f = p.frame,
    live = useStore("live"),
    stats = useStore("stats"),
    ledger = useStore("ledger"),
    features = useStore("features")[s],
    clock = useStore("clock"),
    quote = live?.markets[s];
  const host = useRef<HTMLDivElement>(null),
    root = useRef<HTMLDivElement>(null),
    api = useRef<ReturnType<typeof mount> | null>(null);
  const [obs, observed] = useState<Observation[]>([]);
  function mergeObs(next: Observation[]) {
    observed((prev) =>
      [...new Map([...prev, ...next].map((v) => [v.t, v])).values()]
        .sort((a, b) => a.t - b.t)
        .slice(-2400),
    );
  }
  const [history, save] = useState<Bar[]>([]),
    [more, can] = useState(false),
    [error, fail] = useState(""),
    [menu, show] = useState(false),
    [hover, focus] = useState<number>(),
    [tool, choose] = useState(0),
    [drawings, draw] = useState<Shape[]>([]),
    [draft, point] = useState<Point[]>([]),
    [remove, del] = useState(false),
    [pixels, redraw] = useState<Record<string, number[]>>({});
  const prec = digits(s, stats[s]?.tick);
  const key = "draw:" + s + f,
    base = "/archive?s=" + s + "&f=" + f;
  const now = clock + (live?.health.offset_ms || 0);
  const closed = live?.health.closed;
  const [minute, current] = useState<Bar>();
  useEffect(() => {
    if (f !== "1m" || !live?.health.connected) return;
    const ctl = new AbortController();
    async function poll() {
      try {
        const res = await fetch(
          "/api/candles?symbol=" + s.slice(0, -4) + "&interval=1m",
          { signal: ctl.signal },
        );
        if (!res.ok) return;
        const last = (await res.json()).at(-1);
        if (
          !ctl.signal.aborted &&
          last?.time >= 1796083200000 &&
          last.low > 0 &&
          last.high >= last.close
        )
          current({
            ...last,
            partial: true,
            end: last.time + 60000,
            volume: NaN,
          });
      } catch {}
    }
    void poll();
    const timer = setInterval(poll, 12000);
    return () => {
      ctl.abort();
      clearInterval(timer);
    };
  }, [f, s, live?.health.connected]);
  const baseTail = history.at(-1);
  const tail = minute && minute.time === baseTail?.end ? minute : baseTail;
  const forming =
    quote &&
    tail &&
    live?.health.connected &&
    clock - quote.last_received < 16000 &&
    quote.minute >= tail.time &&
    quote.minute < tail.end
      ? quote
      : undefined;
  const rows = useMemo(() => {
    if (!tail) return history;
    const value = forming
      ? {
          ...tail,
          close: forming.last,
          high: Math.max(tail.high, forming.last),
          low: Math.min(tail.low, forming.last),
        }
      : tail;
    return [...(tail === minute ? history : history.slice(0, -1)), value];
  }, [forming, tail, history, minute]);
  const shown = rows.find((r) => r.time === hover) || rows.at(-1);
  const legend = useMemo(
    () =>
      p.ind
        .filter((k) => k.startsWith("EMA"))
        .map((k) => [k, compute(history, k)[0].at(-1)] as const),
    [p.ind, history],
  );
  useEffect(() => {
    let stop = false;
    async function load() {
      try {
        const res = await fetch(base, { cache: "no-store" });
        if (!res.ok) throw Error("Archive unavailable");
        const d = await res.json();
        if (stop) return;
        mergeObs(d.observations || []);
        save((old) => normalize([...old, ...d.bars]).slice(-2400));
        can(d.more);
        fail(d.bars.length ? "" : "No eligible candles");
      } catch {
        if (!stop) fail("History unavailable");
      }
    }
    void load();
    const timer = setInterval(load, 60000);
    return () => {
      stop = true;
      clearInterval(timer);
    };
  }, [base, closed]);
  async function older() {
    try {
      const res = await fetch(base + "&before=" + history[0].time);
      if (!res.ok) throw Error();
      const d = await res.json();
      mergeObs(d.observations || []);
      save((old) => normalize([...d.bars, ...old]).slice(-2400));
      can(d.more && d.bars.length > 0);
    } catch {
      fail("History unavailable");
    }
  }
  useEffect(() => {
    const a = (api.current = mount(host.current!, prec, p.up, p.down));
    const timer = setTimeout(() => {
      try {
        draw(JSON.parse(localStorage.getItem(key) || "[]"));
      } catch {}
    }, 0);
    a.chart.subscribeCrosshairMove((e) =>
      focus(e.time ? Number(e.time) * 1000 : undefined),
    );
    return () => {
      clearTimeout(timer);
      a.chart.remove();
      api.current = null;
    };
  }, [prec, p.up, p.down, key]);
  useEffect(() => {
    const a = api.current;
    if (!a || !history.length) return;
    const { chart, series, volume } = a;
    const data = history.map((r) => ({ ...r, time: utc(r.time) }));
    series.setData(data);
    volume.setData(
      p.ind.includes("Volume")
        ? data.map((r) => ({
            time: r.time,
            value: r.volume,
            color: (r.close >= r.open ? p.up : p.down) + "72",
          }))
        : [],
    );
    if (a.first) {
      chart
        .timeScale()
        .setVisibleLogicalRange({
          from: Math.max(-1, history.length - (full ? 110 : 80)),
          to: history.length + 4,
        });
      a.first = false;
    }
  }, [history, p.up, p.down, p.ind, prec, full]);
  useEffect(() => {
    const last = rows.at(-1);
    if (last?.partial)
      api.current?.series.update({ ...last, time: utc(last.time) });
  }, [rows, p.up, p.down, prec, p.ind]);
  useEffect(() => {
    const a = api.current;
    if (!a || !history.length) return;
    const lines: ReturnType<typeof add>[] = [];
    function add(i: number, color: string) {
      return a!.chart.addSeries(
        LineSeries,
        {
          color,
          lineWidth: 1,
          priceLineVisible: false,
          lastValueVisible: false,
          crosshairMarkerVisible: false,
          priceFormat: { type: "price", precision: prec, minMove: 10 ** -prec },
        },
        i,
      );
    }
    let pane = 0;
    for (const k of p.ind) {
      const i = oscillators.includes(k) ? ++pane : 0;
      compute(history, k).forEach((values, j) => {
        const line = add(
          i,
          (
            {
              "EMA 20": "#f5b943",
              "EMA 50": "#a786ff",
              "EMA 200": "#4f9cff",
            } as Record<string, string>
          )[k] || ["#51c2de", "#f3a63f", "#df76ad", "#8794ff"][j],
        );
        lines.push(line);
        line.setData(
          values.flatMap((value, b) =>
            Number.isFinite(value)
              ? [{ time: utc(history[b].time), value }]
              : [],
          ),
        );
      });
      if (i) a.chart.panes()[i]?.setHeight(90);
    }
    return () => {
      if (api.current === a)
        lines.reverse().forEach((l) => a.chart.removeSeries(l));
    };
  }, [p.ind, history, prec, p.up, p.down]);
  const pos = live?.positions.find(
    (v) => v.account === p.account && v.symbol === s,
  );
  const fills = ledger?.trades;
  useEffect(() => {
    const a = api.current;
    if (!a || !history.length) return;
    const lines: ReturnType<typeof a.series.createPriceLine>[] = [];
    const markers: SeriesMarker<Time>[] = [];
    function level(value: number | null, title: string, color: string) {
      if (value)
        lines.push(
          a!.series.createPriceLine({
            price: value,
            title,
            color,
            lineWidth: 1,
            lineStyle: 2,
          }),
        );
    }
    function mark(time: number, text: string, buy = true) {
      const bar = history.find((b) => b.time <= time && b.end > time);
      if (bar)
        markers.push({
          time: utc(bar.time),
          position: buy ? "belowBar" : "aboveBar",
          color: buy ? p.up : p.down,
          shape: buy ? "arrowUp" : "arrowDown",
          text,
        });
    }
    if (p.ind.includes("Paper fills")) {
      if (pos) {
        level(pos.stop, "SL", p.down);
        level(pos.target, "TP", p.up);
        level(
          pos.price,
          "PnL " + ((pos.mark - pos.price) * pos.qty).toFixed(2),
          "#91a3ff",
        );
        mark(pos.opened, "Entry");
      }
      fills
        ?.filter((v) => v.symbol === s && v.account === p.account)
        .forEach((v) => {
          mark(v.entry_time, "Entry");
          mark(v.exit_time, v.reason, false);
        });
    }
    for (const o of obs) {
      const events = [
        ...(p.ind.includes("Patterns") ? o.patterns : []),
        ...(p.ind.includes("Structure") ? o.structure : []),
      ];
      if (events.length) mark(o.t, events.join(" "));
    }
    a.markers.setMarkers(
      markers.sort((x, y) => Number(x.time) - Number(y.time)),
    );
    return () => {
      if (api.current === a) lines.forEach((l) => a.series.removePriceLine(l));
    };
  }, [obs, history, p.ind, p.account, p.up, p.down, prec, pos, fills, s]);
  function persist(v: Shape[]) {
    draw(v);
    localStorage.setItem(key, JSON.stringify(v));
  }
  useEffect(() => {
    if (!drawings.length && !draft.length && !p.ind.includes("S/R")) return;
    const timer = setInterval(() => {
      const a = api.current;
      if (!a) return;
      const map: Record<string, number[]> = {};
      for (const o of obs) {
        if (!p.ind.includes("S/R")) break;
        const x = a.chart.timeScale().timeToCoordinate(utc(o.t));
        if (x == null || x < -100 || x > a.chart.timeScale().width()) continue;
        const w = a.chart.timeScale().options().barSpacing;
        o.levels.forEach((value, i) => {
          if (value) {
            const y = a.series.priceToCoordinate(value);
            const top = a.series.priceToCoordinate(
              value + (i < 2 ? o.width[i % 2] || 0 : 0) / 2,
            );
            if (y != null)
              map["zone" + i + "-" + o.t] = [
                x,
                y,
                w,
                Math.abs(Number(top) - y),
              ];
          }
        });
      }
      for (const pt of [...drawings.flatMap((v) => v.points), ...draft]) {
        const [time, y] = pt;
        map[String(pt)] = [
          a.chart.timeScale().timeToCoordinate(utc(time)) ?? -9999,
          a.series.priceToCoordinate(y) ?? -9999,
        ];
      }
      redraw((prev) =>
        JSON.stringify(prev) === JSON.stringify(map) ? prev : map,
      );
    }, 60);
    return () => clearInterval(timer);
  }, [drawings, draft, obs, p.ind]);
  function screen(pt: Point) {
    return pixels[String(pt)] ?? [-9999, -9999];
  }
  function shape({ tool: k, points, id }: Shape) {
    const [x, y] = screen(points[0]),
      [u, v] = screen(points[1] || points[0]),
      w = Math.abs(x - u),
      h = Math.abs(y - v);
    const diff = (points[1]?.[1] ?? 0) - points[0][1];
    return (
      <g
        key={id}
        stroke="#9e91ff"
        strokeWidth={remove ? 5 : 1.5}
        onClick={() => remove && persist(drawings.filter((a) => a.id !== id))}
      >
        {k === 1 ? (
          <line x1={0} x2="100%" y1={y} y2={y} />
        ) : k === 3 ? (
          <rect
            x={Math.min(x, u)}
            y={Math.min(y, v)}
            width={w}
            height={h}
            fill="#7762ff33"
          />
        ) : k === 4 ? (
          [0, 0.236, 0.382, 0.5, 0.618, 0.786, 1].map((r) => (
            <g key={r}>
              <line x1={x} x2={u} y1={y + (v - y) * r} y2={y + (v - y) * r} />
              <text x={u} y={y + (v - y) * r}>
                {r}
              </text>
            </g>
          ))
        ) : (
          <line x1={x} y1={y} x2={u} y2={v} />
        )}
        {k === 5 && points.length > 1 && (
          <text x={u} y={v}>
            {price(s, diff)} · {n((100 * diff) / points[0][1])}%
          </text>
        )}
        {k === 6 && points[2] && (
          <>
            <line
              x1={x}
              y1={y}
              x2={screen(points[2])[0]}
              y2={screen(points[2])[1]}
              stroke={p.up}
            />
            <text x={x} y={y}>
              R:R{" "}
              {diff ? n(Math.abs((points[2][1] - points[0][1]) / diff)) : "—"}
            </text>
          </>
        )}
        <circle cx={x} cy={y} r="3" />
      </g>
    );
  }
  return (
    <section className={"panel graph " + (full ? "full" : "")} ref={root}>
      <div className="graphTitle">
        <Pair s={s} />
        <b>{price(s, quote?.last ?? tail?.close)}</b>
        <span className="dim">Spot</span>
        <span className="spacer" />
        <small>
          {tail?.partial
            ? "Forming · " +
              Math.max(0, Math.ceil((tail.end - now) / 1000)) +
              "s"
            : "Closed"}
        </small>
        <button
          title="Fullscreen"
          onClick={() =>
            document.fullscreenElement
              ? document.exitFullscreen()
              : root.current?.requestFullscreen()
          }
        >
          <Maximize2 />
        </button>
      </div>
      <div className="toolbar">
        {Object.keys(intervals).map((k) => (
          <button
            key={k}
            className={f === k ? "on" : ""}
            onClick={() => set({ frame: k })}
          >
            {k}
          </button>
        ))}
        <button title="Indicators" onClick={() => show(!menu)}>
          <SlidersHorizontal />
          {t("Indicators")}
        </button>
        <button
          title="Fit"
          onClick={() => api.current?.chart.timeScale().fitContent()}
        >
          <Expand />
        </button>
        <button
          title="Reset zoom"
          onClick={() => api.current?.chart.timeScale().resetTimeScale()}
        >
          <RotateCcw />
        </button>
        {more && history.length < 2400 && (
          <button onClick={older}>Earlier</button>
        )}
      </div>
      {menu && (
        <div className="indicators">
          <button onClick={() => show(false)}>Done</button>
          {[...overlays, ...oscillators, ...extra].map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={p.ind.includes(k)}
                onChange={() =>
                  set({
                    ind: p.ind.includes(k)
                      ? p.ind.filter((a) => a !== k)
                      : [...p.ind, k],
                  })
                }
              />
              {k}
            </label>
          ))}
          <small>Structure / S/R / patterns · latest 15m only</small>
        </div>
      )}
      <div className="legend">
        {shown && (
          <>
            O {price(s, shown.open)}　H {price(s, shown.high)}　L{" "}
            {price(s, shown.low)}　C {price(s, shown.close)}　V{" "}
            {n(shown.volume)}
            <br />
            {legend.map(([k, v]) => (
              <span
                key={k}
                style={{
                  color:
                    k === "EMA 20"
                      ? "#f5b943"
                      : k === "EMA 50"
                        ? "#a786ff"
                        : "#4f9cff",
                }}
              >
                {k} {price(s, v)}　
              </span>
            ))}
            {p.ind.filter((k) => oscillators.includes(k)).join(" · ")}
          </>
        )}
      </div>
      {f === "15m" && p.ind.includes("S/R") && features && (
        <div className="foot">
          Latest closed ·{" "}
          {[1, 2, 3].map((i) => (
            <span key={i}>
              S{i} {price(s, features["support_" + i])} / R{i}{" "}
              {price(s, features["resistance_" + i])}
            </span>
          ))}
        </div>
      )}
      <div className="plot">
        {full && (
          <div className="tools">
            {tools.map((I, i) => (
              <button
                key={i}
                title={labels[i]}
                className={tool === i && !remove ? "on" : ""}
                onClick={() => {
                  choose(i);
                  del(false);
                  point([]);
                }}
              >
                <I />
              </button>
            ))}
            <button
              title="Delete drawing"
              className={remove ? "on" : ""}
              onClick={() => {
                del(!remove);
                choose(0);
              }}
            >
              <Trash2 />
            </button>
            <button
              title="Undo"
              onClick={() => {
                point([]);
                persist(drawings.slice(0, -1));
              }}
            >
              <Undo2 />
            </button>
            <button
              onClick={() => {
                point([]);
                persist([]);
              }}
            >
              CLR
            </button>
          </div>
        )}
        <div className="surface">
          <div className="canvas" ref={host} />
          {(!rows.length || error) && (
            <div className="loading">{error || "Loading candles…"}</div>
          )}
          <svg
            className="draw"
            style={{ pointerEvents: tool || remove ? "auto" : "none" }}
            onClick={(e) => {
              const a = api.current;
              if (!a || !tool) return;
              const rect = e.currentTarget.getBoundingClientRect(),
                ts = Number(
                  a.chart.timeScale().coordinateToTime(e.clientX - rect.left),
                ),
                y = a.series.coordinateToPrice(e.clientY - rect.top);
              if (!ts || !y) return;
              const points: Point[] = [...draft, [ts * 1000, Number(y)]];
              if (points.length === (tool === 1 ? 1 : tool === 6 ? 3 : 2)) {
                persist([...drawings, { id: Date.now(), tool, points }]);
                point([]);
                choose(0);
              } else point(points);
            }}
          >
            {p.ind.includes("S/R") &&
              Object.entries(pixels)
                .filter(([k]) => k.startsWith("zone"))
                .map(([k, [x, y, w, h]]) => (
                  <rect
                    key={k}
                    x={x}
                    y={y - h}
                    width={w}
                    height={Math.max(2, 2 * h)}
                    fill={Number(k[4]) % 2 ? p.down : p.up}
                    opacity={0.28}
                  />
                ))}
            {drawings.map(shape)}
            {draft.length > 0 && shape({ tool, points: draft, id: -1 })}
          </svg>
        </div>
      </div>
      {full && (
        <small className="foot">
          {tool
            ? labels[tool] +
              " · " +
              (tool === 6 ? "Entry → Stop → Target" : "Select points")
            : "UTC · Closed volume · " + history.length + " bars"}{" "}
          ·{" "}
          <a href="https://www.tradingview.com/">
            TradingView Lightweight Charts™
          </a>
        </small>
      )}
    </section>
  );
}
