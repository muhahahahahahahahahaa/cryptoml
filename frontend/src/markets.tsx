"use client";
import { useState, ReactNode } from "react";
import Link from "next/link";
import { Star, ArrowUpRight } from "lucide-react";
import { useUI, useStore, set, useStatus } from "./lib/store";
import { active, pairs, Signal } from "./lib/core";
import {
  Drawer,
  Grid,
  Badge,
  Panel,
  Pair,
  Spark,
  route,
  Fields,
  useSymbol,
  AccountPicker,
} from "./ui";
export function Watch({
  wide = false,
  small = false,
}: {
  wide?: boolean;
  small?: boolean;
}) {
  const { p, price, n, t } = useUI(),
    live = useStore("live"),
    stats = useStore("stats"),
    features = useStore("features"),
    s = useSymbol(),
    clock = useStore("clock");
  const [q, query] = useState(""),
    [tab, change] = useState("All");
  const filtered = pairs.filter(
    (k) =>
      k.includes(q.toUpperCase()) &&
      (tab === "All" ||
        (tab === "Favorites"
          ? p.favorites.includes(k)
          : tab === "Gainers"
            ? stats[k]?.change > 0
            : stats[k]?.change < 0)),
  );
  const head = wide
    ? [
        "★",
        "Symbol",
        "Price",
        "24h %",
        "Trend · 24h",
        "High",
        "Low",
        "Volume",
        "USDT volume",
        "Bid",
        "Ask",
        "Spread",
        "Spread %",
        "RSI 15m",
        "Trend 15m",
        "Data age",
      ]
    : small
      ? ["Symbol", "Price", "24h %"]
      : ["Symbol", "Price", "24h %", "24h"];
  return (
    <Panel
      title={wide ? "Markets" : "Watchlist"}
      to={wide ? undefined : "/markets"}
      cls="watch"
    >
      {wide && (
        <div className="toolbar">
          <input
            placeholder={t("Search")}
            value={q}
            onChange={(e) => query(e.target.value)}
          />
          {["All", "Favorites", "Gainers", "Losers"].map((k) => (
            <button
              key={k}
              className={tab === k ? "on" : ""}
              onClick={() => change(k)}
            >
              {t(k)}
            </button>
          ))}
          <button onClick={() => set({ compact: !p.compact })}>
            {p.compact ? "Comfortable" : "Compact"}
          </button>
        </div>
      )}
      <Grid
        sort={wide}
        head={head}
        rows={filtered.map((k) => {
          const m = live?.markets[k],
            a = stats[k],
            f = features[k],
            fav = p.favorites.includes(k),
            last = m?.last,
            up = a?.change >= 0;
          const cells = [
            <Link
              key="s"
              className={s === k ? "selected" : ""}
              href={route(k)}
              onClick={() => set({ symbol: k })}
            >
              <Pair s={k} />
            </Link>,
            <span
              key={last}
              className={
                p.flash
                  ? Number(last) >= Number(m?.open)
                    ? "flashUp"
                    : "flashDown"
                  : ""
              }
            >
              {price(k, last)}
            </span>,
            <span key="change" className={up ? "up" : "down"}>
              {a?.change != null ? (up ? "+" : "") + n(a.change) + "%" : "—"}
            </span>,
          ];
          if (!small)
            cells.push(<Spark key="spark" values={a?.points || []} />);
          return wide
            ? [
                <button
                  key="fav"
                  aria-label={"Favorite " + k}
                  onClick={() =>
                    set({
                      favorites: fav
                        ? p.favorites.filter((v) => v !== k)
                        : [...p.favorites, k],
                    })
                  }
                >
                  <Star fill={fav ? "#f59e0b" : "none"} />
                </button>,
                ...cells,
                price(k, a?.high),
                price(k, a?.low),
                n(a?.volume),
                n(a?.quote),
                price(k, m?.bid),
                price(k, m?.ask),
                price(k, m?.spread),
                n((Number(m?.spread) / Number(m?.ask)) * 100, 5),
                n(f?.rsi_14),
                f?.market_trend,
                m?.received
                  ? Math.max(0, Math.floor((clock - m.received) / 1000)) + "s"
                  : "—",
              ]
            : cells;
        })}
      />
    </Panel>
  );
}
export function Decision({ signal }: { signal?: Signal }) {
  const { p, n, price, date } = useUI(),
    x = useStore("live"),
    s = useSymbol(),
    status = useStatus();
  const r =
      signal ||
      x?.recommendations.find((a) => a.symbol === s && a.account === p.account),
    sym = r?.symbol || s;
  const state =
    status === "DISCONNECTED" || status === "STALE"
      ? status
      : r?.decision === "LONG" && !r.active
        ? "EXPIRED"
        : r?.decision || "Unavailable";
  const rows: [string, ReactNode][] = [
    ["Market", "Spot · Long only"],
    ["Current price", price(sym, x?.markets[sym]?.last)],
    ["Model", r?.model_name],
    ["Strategy", r ? r.entry_policy + " + " + r.exit_policy : "—"],
    ["Decision time", date(r?.decision_timestamp || 0)],
    ["Expires", date(r?.entry_valid_until || 0)],
    ["Freshness", r?.model_freshness],
    ["Data quality", r?.feature_quality],
    ["Reason", r?.rejection_reason],
    ["Entry", price(sym, r?.entry_price_estimate)],
    ["Stop loss", price(sym, r?.stop_loss)],
    ["Take profit", price(sym, r?.take_profit)],
    ["R:R", r?.risk_reward_ratio],
    ["Hold (min)", r?.maximum_holding_minutes],
    ["ATR", price(sym, r?.atr)],
    ["Quantity", n(r?.position_quantity, 7)],
    ["Notional", n(r?.position_notional)],
    ["Risk budget", n(r?.risk_budget_usdt)],
    ["Commission", n(r?.estimated_commission, 4)],
    ["Spread", n(r?.estimated_spread, 4)],
    ["Slippage", n(r?.estimated_slippage, 4)],
    ["Cost (R)", n(r?.estimated_cost_r, 4)],
    ["Baseline EV (R)", n(r?.baseline_expected_net_r, 4)],
  ];
  return (
    <Panel title="AI Signals" action={<Badge v={state} />} cls="decision">
      <Link className="pick" href={route(sym)}>
        <Pair s={sym} />
        <ArrowUpRight />
      </Link>
      <Fields rows={rows} />
      <p>
        Baseline probability
        <br />
        1.5 ATR SL / 2R TP / 4h
      </p>
      <Fields
        rows={["tp", "sl", "timeout"].map((k) => [
          k.toUpperCase(),
          n(r?.["baseline_p_" + k], 4),
        ])}
      />
    </Panel>
  );
}
export function Signals({ brief = false }: { brief?: boolean }) {
  const { p, n, price, date, t } = useUI(),
    x = useStore("live"),
    status = useStatus(),
    rejections = useStore("rejections"),
    clock = useStore("clock");
  const [filter, select] = useState("All"),
    [policy, choose] = useState(""),
    [id, open] = useState("");
  const detail = x?.recommendations.find((r) => r.signal_id === id);
  const rows =
    x?.recommendations.filter(
      (r) =>
        r.account === p.account &&
        (!policy || r.exit_policy === policy) &&
        (filter === "All" ||
          (filter === "Active"
            ? status === "READY" && active(r, x.health)
            : r.decision === "LONG" && !r.active)),
    ) || [];
  return (
    <Panel title="AI recommendations" to={brief ? "/signals" : undefined}>
      {!brief && (
        <div className="toolbar">
          <AccountPicker />
          <select
            aria-label="Exit strategy"
            onChange={(e) => choose(e.target.value)}
          >
            <option value="">All policies</option>
            {["P00", "P06", "P10", "P15"].map((k) => (
              <option key={k}>{k}</option>
            ))}
          </select>
          {["All", "Active", "Expired", "Rejected"].map((k) => (
            <button
              key={k}
              className={filter === k ? "on" : ""}
              onClick={() => select(k)}
            >
              {t(k)}
            </button>
          ))}
        </div>
      )}
      {filter === "Rejected" ? (
        <Grid
          head={["Symbol", "Time", "Reason"]}
          rows={rejections
            .filter((r) => r.account === p.account)
            .map((r) => [r.symbol, date(+r.time), r.reason])}
        />
      ) : (
        <Grid
          head={[
            "Symbol",
            "Decision",
            "Strategy",
            "Model",
            ...(brief
              ? []
              : [
                  "Entry",
                  "SL",
                  "TP",
                  "RR",
                  "Cost R",
                  "EV R",
                  "Age",
                  "Expires",
                  "Reason",
                  "Chart",
                ]),
          ]}
          rows={rows.map((r) => [
            <button key="s" onClick={() => open(r.signal_id)}>
              <Pair s={r.symbol} />
            </button>,
            <Badge
              key="d"
              v={
                status === "STALE" || status === "DISCONNECTED"
                  ? status
                  : r.decision === "LONG" && !r.active
                    ? "EXPIRED"
                    : r.decision
              }
            />,
            r.entry_policy + " + " + r.exit_policy,
            r.model_name,
            ...(brief
              ? []
              : [
                  price(r.symbol, r.entry_price_estimate),
                  price(r.symbol, r.stop_loss),
                  price(r.symbol, r.take_profit),
                  r.risk_reward_ratio,
                  n(r.estimated_cost_r, 4),
                  n(r.baseline_expected_net_r, 4),
                  Math.max(
                    0,
                    Math.floor(
                      (clock +
                        (x?.health.offset_ms || 0) -
                        r.decision_timestamp) /
                        1000,
                    ),
                  ) + "s",
                  date(r.entry_valid_until),
                  r.rejection_reason,
                  <Link key="chart" href={route(r.symbol)}>
                    Chart ↗
                  </Link>,
                ]),
          ])}
          empty="No matching recommendations"
        />
      )}
      {detail && (
        <Drawer close={() => open("")}>
          <Decision signal={detail} />
        </Drawer>
      )}
    </Panel>
  );
}
export function Analysis() {
  const { price, n, date } = useUI(),
    s = useSymbol(),
    f = useStore("features")[s] || {},
    names = Object.keys(f);
  const groups: [string, string[]][] = [
    ["Candlestick patterns", names.slice(49, 74)],
    ["Chart patterns", names.slice(196, 216)],
    ["Market structure", names.slice(74, 94)],
    [
      "Volume & volatility",
      [
        "buy_pressure",
        "sell_pressure",
        "cvd",
        "volume_delta",
        "relative_volume_50",
        "historical_volatility_20",
        "mtf_volume_confirmation",
        "mtf_trend_score",
        "mtf_trend_conflict",
      ],
    ],
  ];
  return (
    <>
      <Panel title="Market Analysis" action={<Pair s={s} />}>
        <p>
          {date(Number(f.close_time))} ·{" "}
          {Object.values(f).filter((x) => x != null).length} / 266 available · —
          unavailable
        </p>
        <Grid
          head={[
            "Frame",
            "Trend",
            "RSI",
            "ADX",
            "MACD hist",
            "ATR %",
            "EMA200 dist.",
            "Vol ratio",
            "Support",
            "Resistance",
            "BOS ↑ / ↓",
            "CHoCH ↑ / ↓",
          ]}
          rows={["15m", "30m", "1h", "4h"].map((tf) => {
            const v = (k: string) =>
              f[(tf === "15m" ? "" : "tf" + tf + "_") + k];
            return [
              tf,
              ...[
                "market_trend",
                "rsi_14",
                "adx_14",
                "macd_hist",
                "atr_percent",
                "distance_ema_200",
                "volume_ratio",
              ].map((k) => n(v(k), k === "macd_hist" ? 8 : 3)),
              price(s, v("support_1")),
              price(s, v("resistance_1")),
              ...["bos", "choch"].map(
                (k) =>
                  n(v("bullish_" + k), 0) + " / " + n(v("bearish_" + k), 0),
              ),
            ];
          })}
        />
        <p>
          RSI · momentum　 ADX · trend strength　 ATR · range　 MTF · agreement,
          not probability. EMA 20 / 50 / 200 ·{" "}
          {["ema_20", "ema_50", "ema_200"]
            .map((k) => price(s, f[k]))
            .join(" / ")}
        </p>
      </Panel>
      <div className="cards">
        {groups.map(([k, cols]) => (
          <Panel key={k} title={k}>
            <Fields
              rows={cols.map((key) => [
                key.replaceAll("_", " "),
                n(f[key], Number.isInteger(f[key]) ? 0 : 6),
              ])}
            />
          </Panel>
        ))}
      </div>
    </>
  );
}
export function Models() {
  const models = useStore("models"),
    x = useStore("live"),
    counts = useStore("ledger")?.counts,
    { date, n } = useUI(),
    status = useStatus();
  return (
    <div className="two">
      {["M0", "M3"].map((k) => {
        const m = models[k],
          pred = x?.predictions.find((r) => r.model === k);
        return (
          <Panel
            title={k + " · CatBoost"}
            key={k}
            action={<Badge v={m?.status || "Unavailable"} />}
          >
            {m && (
              <>
                <p className="warn">
                  Aged model · {m.age_days} days · Shadow research only
                </p>
                <Fields
                  rows={[
                    [
                      "Training",
                      k === "M0" ? "Expanding" : "Rolling 36 months",
                    ],
                    ["Cutoff", new Date(m.cutoff).toISOString()],
                    ["Inputs", m.columns.length],
                    ["Calibration", "Logistic · " + m.prior_rows + " OOF"],
                    ["Version", m.version],
                    ["Readiness", status],
                    ["Predictions", counts?.[k] ?? 0],
                    ["Duration ms", n(pred?.duration_ms)],
                    ["Last prediction", date(pred?.predicted_at || 0)],
                  ]}
                />
                <details>
                  <summary>Selected features</summary>
                  {m.columns.join(" · ")}
                </details>
              </>
            )}
          </Panel>
        );
      })}
    </div>
  );
}
