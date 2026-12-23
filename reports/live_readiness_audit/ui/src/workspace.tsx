"use client";
import AuditPanel from "./readiness";
import dynamic from "next/dynamic";
import { usePathname } from "next/navigation";
import { useState, ReactNode } from "react";
import {
  PanelLeft,
  PanelRight,
  Activity,
  Wallet,
  Layers,
  Radio,
  TrendingUp,
  ArrowDownRight,
  Coins,
  ChartSpline,
} from "lucide-react";
import {
  links,
  Panel,
  Grid,
  Fields,
  AccountPicker,
  Badge,
  useSymbol,
  Empty,
} from "./ui";
import { Watch, Signals, Models, Decision, Analysis } from "./markets";
import {
  Accounts,
  Positions,
  History,
  Performance,
  Compare,
  Equity,
} from "./paper";
import { useStore, useUI, useStatus, set } from "./lib/store";
import { active, intervals, pairs, readiness } from "./lib/core";
import { overlays, oscillators, extra } from "./lib/indicators";
const Chart = dynamic(() => import("./chart"), {
  ssr: false,
  loading: () => (
    <section className="panel graph">
      <Empty label="Loading chart…" />
    </section>
  ),
});
function Progress({ brief = false }: { brief?: boolean }) {
  const h = useStore("live")?.health,
    { date } = useUI(),
    s = useSymbol(),
    status = useStatus(),
    ready = readiness(h),
    m = h?.thresholds,
    frames = ["15m", "30m", "1h", "4h"];
  return (
    <Panel
      title="Engine readiness"
      to={brief ? "/health" : undefined}
      action={<Badge v={status} />}
    >
      {brief ? (
        <div className="progress">
          {frames.map((k) => {
            const a = h?.progress?.[s];
            return (
              <div key={k}>
                <b>{k}</b>
                {a ? (
                  <>
                    <progress
                      value={Math.min(a.counts[k], a.required)}
                      max={a.required}
                    />
                    {a.counts[k]} / {a.required}
                  </>
                ) : (
                  "—"
                )}
              </div>
            );
          })}
        </div>
      ) : (
        <Grid
          head={["Symbol", ...frames, "4h left", "Earliest UTC*", "Features"]}
          rows={pairs.map((sym) => {
            const a = h?.progress?.[sym],
              left = a ? Math.max(0, a.required - a.counts["4h"]) : 0;
            return [
              sym,
              ...frames.map((k) =>
                a ? (
                  <div key={k}>
                    {a.counts[k]} / {a.required}
                    <br />
                    <progress
                      value={Math.min(a.counts[k], a.required)}
                      max={a.required}
                    />
                  </div>
                ) : (
                  "—"
                ),
              ),
              a ? left : "—",
              h?.closed && left
                ? new Date((Math.floor(h.closed / 14400000) + left) * 14400000)
                    .toISOString()
                    .slice(0, 16)
                : "—",
              a?.ready ? "Complete" : "Waiting",
            ];
          })}
        />
      )}
      <p>
        {ready
          ? "Feature check passed"
          : "Waiting for closed bars and fresh quotes"}{" "}
        · M3 {m?.M3?.scores ?? "—"} / {m?.M3?.minimum ?? "—"} scores
      </p>
      {!brief && (
        <>
          <Fields
            rows={[
              ["M0 cut · R", m?.M0?.cut],
              ["M3 cut · R", m?.M3?.cut ?? "Unavailable"],
              ["M3 prior days", m?.M3?.prior_days],
            ]}
          />
          <p>
            * Assumes uninterrupted 4h history. M3 also requires a prior score
            window. {date(h?.closed || 0)}
          </p>
        </>
      )}
    </Panel>
  );
}
function Health({ brief = false }: { brief?: boolean }) {
  const x = useStore("live"),
    h = x?.health,
    models = useStore("models"),
    ws = useStore("ws"),
    http = useStore("http"),
    clock = useStore("clock"),
    status = useStatus(),
    { date, n } = useUI();
  const obj = h as unknown as Record<string, number | string>;
  const last = Math.max(
    0,
    ...Object.values(x?.markets || {}).map((v) => v.received || 0),
  );
  const ready = status === "READY" && readiness(h),
    model = ready && models.M0 && models.M3;
  const rows: [string, ReactNode][] = [
    ["FastAPI", <Badge key="a" v={http} />],
    ["WebSocket", <Badge key="b" v={ws} />],
    ["Binance", h?.connected ? "Connected" : "Disconnected"],
    [
      "Paper engine",
      h?.stage === "paper" && model && h?.thresholds?.M3?.cut != null
        ? "Shadow only"
        : status === "READY"
          ? "Waiting"
          : status,
    ],
    ["Last exchange event", date(h?.last_event || 0)],
    ["Last received", date(last)],
    ["Data age", last ? n((clock - last) / 1000) + " s" : "—"],
    ["Offset ms", h?.offset_ms],
    ["Feature engine", ready ? "Ready" : "Waiting"],
    ["Models", model ? "Shadow only" : "Waiting"],
    ...[
      "reconnects",
      "missing",
      "error",
      "cpu_percent",
      "ram_mb",
      "disk_free_gb",
    ].map((k): [string, ReactNode] => [k.replaceAll("_", " "), obj?.[k]]),
    ["Last inference", date(Number(obj?.last_inference))],
    ["Next inference", date(Number(obj?.next_inference))],
  ];
  const card = (
    <Panel title="System Health" to={brief ? "/health" : undefined}>
      <Fields rows={brief ? rows.slice(0, 6) : rows} />
    </Panel>
  );
  return brief ? (
    card
  ) : (
    <>
      <Progress />
      <AuditPanel />
      <div className="two">
        {card}
        <Models />
      </div>
    </>
  );
}
function Settings() {
  const { p, t } = useUI();
  return (
    <div className="cards">
      <Panel title="Settings">
        <Fields
          rows={[
            [
              "Language",
              <select
                key="lang"
                aria-label="Language"
                value={p.lang}
                onChange={(e) => set({ lang: e.target.value })}
              >
                <option value="en">English</option>
                <option value="mn">Монгол</option>
              </select>,
            ],
            ...Object.entries({
              theme: ["dark", "light"],
              zone: ["UTC", "Asia/Ulaanbaatar"],
              locale: ["en-US", "de-DE", "mn-MN"],
              symbol: pairs,
              frame: Object.keys(intervals),
            }).map(([k, list]): [string, ReactNode] => [
              (
                {
                  theme: "Theme",
                  zone: "Timezone",
                  symbol: "Default symbol",
                  frame: "Default timeframe",
                  locale: "Number format",
                } as Record<string, string>
              )[k],
              <select
                key={k}
                value={String(p[k as keyof typeof p])}
                onChange={(e) => set({ [k]: e.target.value })}
              >
                {list.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>,
            ]),
            ...(["up", "down"] as const).map((k): [string, ReactNode] => [
              k,
              <input
                type="color"
                key={k}
                value={p[k]}
                onChange={(e) => set({ [k]: e.target.value })}
              />,
            ]),
            ...(["compact", "flash", "sound", "notify"] as const).map(
              (k): [string, ReactNode] => [
                k,
                <input
                  type="checkbox"
                  key={k}
                  checked={p[k]}
                  onChange={async (e) => {
                    const on = e.target.checked;
                    if (
                      k === "notify" &&
                      on &&
                      (!("Notification" in window) ||
                        (await Notification.requestPermission()) !== "granted")
                    )
                      return;
                    set({ [k]: on });
                  }}
                />,
              ],
            ),
          ]}
        />
      </Panel>
      <Panel title={t("Indicators")}>
        <div className="choices">
          {[...overlays, ...oscillators, ...extra].map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={p.ind.includes(k)}
                onChange={() =>
                  set({
                    ind: p.ind.includes(k)
                      ? p.ind.filter((v) => v !== k)
                      : [...p.ind, k],
                  })
                }
              />
              {k}
            </label>
          ))}
        </div>
      </Panel>
      <Panel title="Favorites">
        <div className="choices">
          {pairs.map((k) => (
            <label key={k}>
              <input
                type="checkbox"
                checked={p.favorites.includes(k)}
                onChange={() =>
                  set({
                    favorites: p.favorites.includes(k)
                      ? p.favorites.filter((v) => v !== k)
                      : [...p.favorites, k],
                  })
                }
              />
              {k}
            </label>
          ))}
        </div>
        <p>
          Read only · Spot Long · 0.5% risk · 2% total · 3 positions · M0 / M3
        </p>
      </Panel>
    </div>
  );
}
function Terminal({ s }: { s: string }) {
  const [left, l] = useState(true),
    [right, r] = useState(true),
    [tab, pick] = useState("Positions"),
    p = useStore("pref");
  return (
    <>
      <div className="toolbar">
        <button onClick={() => l(!left)}>
          <PanelLeft />
          Markets
        </button>
        <button onClick={() => r(!right)}>
          <PanelRight />
          AI
        </button>
        <span className="spacer" />
        <AccountPicker />
      </div>
      <div
        className={"terminal " + (left ? "left " : "") + (right ? "right" : "")}
      >
        {left && <Watch small />}
        <Chart s={s} full />
        {right && <Decision />}
      </div>
      <div className="activity">
        <div className="toolbar">
          {["Positions", "History", "Signals"].map((k) => (
            <button
              className={tab === k ? "on" : ""}
              key={k}
              onClick={() => pick(k)}
            >
              {k}
            </button>
          ))}
        </div>
        {tab === "Positions" ? (
          <Positions id={p.account} />
        ) : tab === "History" ? (
          <History id={p.account} />
        ) : (
          <Signals brief />
        )}
      </div>
    </>
  );
}
function Dashboard({ s }: { s: string }) {
  const { p, t, n } = useUI(),
    x = useStore("live"),
    a = x?.accounts.find((a) => a.id === p.account),
    status = useStatus();
  const cards: [string, ReactNode, typeof Wallet][] = [
    ["Equity", n(a?.equity), Wallet],
    ["Daily PnL", n(a?.daily_pnl), ChartSpline],
    ["Total return", a ? n((a.equity - 1000) / 10) + "%" : "—", TrendingUp],
    [
      "Open positions",
      a ? Object.keys(a.positions).length + " / 3" : "—",
      Layers,
    ],
    ["Available cash", n(a?.cash), Coins],
    ["Drawdown", a ? n(a.drawdown * 100) + "%" : "—", ArrowDownRight],
    [
      "Active signals",
      x && status === "READY"
        ? x.recommendations.filter(
            (r) => r.account === p.account && active(r, x.health),
          ).length
        : "—",
      Radio,
    ],
    ["System status", <Badge key="state" v={status} />, Activity],
  ];
  return (
    <>
      <div className="kpis">
        {cards.map(([k, v, I]) => (
          <div className="kpi" key={k}>
            <small>
              <I />
              {t(k)}
            </small>
            <b>{v}</b>
          </div>
        ))}
      </div>
      <div className="major">
        <Chart s={s} />
        <Watch />
      </div>
      <div className="thirds">
        <Signals brief />
        <div className="stack">
          <Equity id={p.account} />
          <Progress brief />
        </div>
        <Health brief />
      </div>
      <div className="two">
        <Positions id={p.account} />
        <History id={p.account} />
      </div>
      <Compare brief />
    </>
  );
}
export default function Workspace() {
  const path = usePathname(),
    [, k, id] = path.split("/"),
    s = useSymbol(),
    { p, t } = useUI(),
    a = useStore("live")?.accounts.find((a) => a.id === p.account);
  const screens: Record<string, ReactNode> = {
    "": <Dashboard s={s} />,
    markets: <Watch wide />,
    trade: pairs.includes(id) ? (
      <Terminal s={s} />
    ) : (
      <Empty label="Unsupported symbol" />
    ),
    signals: <Signals />,
    analysis: <Analysis />,
    models: <Models />,
    paper: <Accounts id={id ? Number(id) : undefined} />,
    positions: <Positions />,
    history: <History />,
    performance: a ? (
      <Performance a={a} />
    ) : (
      <Empty label="Account unavailable" />
    ),
    strategies: <Compare />,
    health: <Health />,
    settings: <Settings />,
  };
  return (
    <>
      {k !== "trade" && (
        <div className="pageTitle">
          <h1>{t(links.find((v) => v[0] === k)?.[1] || "Dashboard")}</h1>
          <span className="spacer" />
          {["", "performance"].includes(k) && (
            <>
              <small>USDT</small>
              <AccountPicker />
            </>
          )}
        </div>
      )}
      {screens[k]}
    </>
  );
}
