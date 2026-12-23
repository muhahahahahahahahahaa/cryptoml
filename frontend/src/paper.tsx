"use client";
import { useState, ReactNode } from "react";
import Link from "next/link";
import { useUI, useStore } from "./lib/store";
import { strategy, Account, Trade, pairs } from "./lib/core";
import {
  Panel,
  Grid,
  Pair,
  Badge,
  Fields,
  Spark,
  Empty,
  Drawer,
  route,
} from "./ui";
export function Positions({ id }: { id?: number }) {
  const x = useStore("live"),
    { price, n } = useUI(),
    now = useStore("clock") + (x?.health.offset_ms || 0);
  return (
    <Panel title="Open positions" to={id ? "/positions" : undefined}>
      <Grid
        empty="No open positions"
        head={[
          "Account",
          "Symbol",
          "Side",
          "Entry",
          "Mark",
          "Quantity",
          "Notional",
          "SL",
          "TP",
          "Progress",
          "PnL",
          "PnL %",
          "Risk",
          "Held",
          "Left",
          "Status",
        ]}
        rows={(x?.positions || [])
          .filter((v) => !id || id === v.account)
          .map((v) => [
            "#" + v.account + " " + strategy(x!.accounts[v.account - 1]),
            <Link key="link" href={route(v.symbol)}>
              <Pair s={v.symbol} />
            </Link>,
            "Long",
            price(v.symbol, v.price),
            price(v.symbol, v.mark),
            n(v.qty, 8),
            n(v.qty * v.mark),
            price(v.symbol, v.stop),
            price(v.symbol, v.target),
            <progress
              key="pr"
              value={Math.max(0, v.mark - v.stop)}
              max={v.target - v.stop}
              title={"Entry " + v.price}
            />,
            n(v.qty * (v.mark - v.price) - v.entry_fee),
            n(100 * (v.mark / v.price - 1)),
            n(v.risk),
            n((now - v.opened) / 60000, 0) + "m",
            n(Math.max(0, v.deadline - now) / 60000, 0) + "m",
            v.unresolved ? "Unresolved" : "Open",
          ])}
      />
    </Panel>
  );
}
function download(rows: Trade[]) {
  const keys = Object.keys(rows[0]) as (keyof Trade)[];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(
      [
        [
          keys.join(","),
          ...rows.map((r) => keys.map((k) => JSON.stringify(r[k])).join(",")),
        ].join("\n"),
      ],
      { type: "text/csv" },
    ),
  );
  a.download = "paper-trades.csv";
  a.click();
  URL.revokeObjectURL(a.href);
}
export function History({ id }: { id?: number }) {
  const trades = useStore("ledger")?.trades || [],
    { date, n, price } = useUI(),
    accounts = useStore("live")?.accounts || [];
  const [filters, filter] = useState<Record<string, string>>({}),
    [page, go] = useState(0),
    [detail, open] = useState<Trade>(),
    [sort, order] = useState("Newest");
  const update = (k: string, v: string) => {
    go(0);
    filter({ ...filters, [k]: v });
  };
  const rows = trades
    .filter(
      (v) =>
        (!id || id === v.account) &&
        (!filters.Account || +filters.Account === v.account) &&
        (!filters.Symbol || filters.Symbol === v.symbol) &&
        (!filters.Strategy ||
          accounts.some(
            (a) => a.id === v.account && strategy(a) === filters.Strategy,
          )) &&
        (!filters.Exit || filters.Exit === v.reason) &&
        (!filters.From || v.exit_time >= Date.parse(filters.From)) &&
        (!filters.To || v.exit_time < Date.parse(filters.To) + 86400000),
    )
    .sort((a, b) =>
      sort === "Net"
        ? b.net - a.net
        : sort === "Oldest"
          ? a.exit_time - b.exit_time
          : b.exit_time - a.exit_time,
    );
  const opts: Record<string, string[]> = {
    Account: accounts.map((a) => String(a.id)),
    Symbol: pairs,
    Strategy: accounts.map(strategy),
    Exit: [...new Set(trades.map((v) => v.reason))],
  };
  return (
    <Panel
      title={id ? "Recent trades" : "Trade History"}
      to={id ? "/history" : undefined}
    >
      {!id && (
        <div className="toolbar">
          {Object.entries(opts).map(([k, list]) => (
            <select
              key={k}
              aria-label={k}
              onChange={(e) => update(k, e.target.value)}
            >
              <option value="">{k}</option>
              {list.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          ))}
          {["From", "To"].map((k) => (
            <label key={k}>
              {k} UTC{" "}
              <input type="date" onChange={(e) => update(k, e.target.value)} />
            </label>
          ))}
          <select aria-label="Sort" onChange={(e) => order(e.target.value)}>
            <option>Newest</option>
            <option>Oldest</option>
            <option>Net</option>
          </select>
          <button disabled={!rows.length} onClick={() => download(rows)}>
            Export CSV
          </button>
        </div>
      )}
      <Grid
        empty="No completed trades"
        head={[
          "Symbol",
          "Exit time",
          "Account",
          "Entry",
          "Exit",
          "Qty",
          "Gross",
          "Net",
          "Fees¹",
          "Spread",
          "Slippage",
          "R",
          "Min",
          "Reason",
        ]}
        rows={rows.slice(page * 25, page * 25 + (id ? 5 : 25)).map((v) => [
          <button key="symbol" onClick={() => open(v)}>
            <Pair s={v.symbol} />
          </button>,
          date(v.exit_time),
          v.account,
          price(v.symbol, v.entry),
          price(v.symbol, v.exit),
          n(v.qty, 8),
          n(v.qty * (v.exit - v.entry)),
          n(v.net),
          n(v.fees, 4),
          n(v.spread, 4),
          n(0.0001 * v.qty * (v.entry + v.exit), 4),
          n(v.realized_r),
          (v.exit_time - v.entry_time) / 60000,
          v.reason,
        ])}
      />
      {!id && !!rows.length && (
        <div className="toolbar">
          <button disabled={!page} onClick={() => go(page - 1)}>
            ←
          </button>
          {page + 1} / {Math.ceil(rows.length / 25)}
          <button
            disabled={page * 25 + 25 >= rows.length}
            onClick={() => go(page + 1)}
          >
            →
          </button>
          ¹ Includes slippage · latest 5,000 fills
        </div>
      )}
      {detail && (
        <Drawer close={() => open(undefined)}>
          <Link href={route(detail.symbol)}>Chart ↗</Link>
          <Spark large values={[detail.entry, detail.exit]} />
          <Fields
            rows={Object.entries(detail).map(([k, v]) => [k, String(v)])}
          />
        </Drawer>
      )}
    </Panel>
  );
}
export function Equity({ id }: { id: number }) {
  const ledger = useStore("ledger"),
    { n, date } = useUI(),
    rows = ledger?.equity.filter((r) => r.id === id) || [];
  return (
    <Panel
      title="Account equity"
      to="/performance"
      action={<b>{n(rows.at(-1)?.equity)} USDT</b>}
    >
      {rows.length > 1 ? (
        <>
          <Spark values={rows.map((r) => r.equity)} large color="#9879ff" />
          <div className="foot">
            {date(rows[0].time)} → {date(rows.at(-1)!.time)}
          </div>
        </>
      ) : (
        <Empty label="Insufficient samples" />
      )}
    </Panel>
  );
}
export function Accounts({ id }: { id?: number }) {
  const accounts = useStore("live")?.accounts || [],
    { n, date } = useUI(),
    summary = useStore("summary"),
    ledger = useStore("ledger");
  return (
    <>
      <div className={id ? "two" : "cards"}>
        {accounts
          .filter((a) => !id || id === a.id)
          .map((a) => {
            const positions = Object.values(a.positions),
              stat = summary.find(
                (v) => v.period === "all" && v.account === a.id,
              );
            return (
              <Link key={a.id} href={"/paper/" + a.id}>
                <Panel
                  title={"#" + a.id + "　" + strategy(a)}
                  action={
                    <Badge
                      v={
                        a.halt
                          ? "HALTED"
                          : positions.some((p) => p.unresolved)
                            ? "BLOCKED"
                            : "PAPER"
                      }
                    />
                  }
                >
                  <div className="amount">
                    {n(a.equity)} <small>USDT</small>
                  </div>
                  <Fields
                    rows={[
                      ["Available cash", n(a.cash)],
                      ["Daily PnL", n(a.daily_pnl)],
                      ["Total PnL", n(a.equity - 1000)],
                      ["Total return", n((a.equity - 1000) / 10) + "%"],
                      ["Unrealized", n(a.equity - 1000 - a.realized)],
                      ["Realized", n(a.realized)],
                      ["Open positions", positions.length + " / 3"],
                      [
                        "Risk used",
                        n(
                          (positions.reduce((v, r) => v + r.risk, 0) /
                            a.equity) *
                            100,
                        ) + "% / 2%",
                      ],
                      ["Drawdown", n(a.drawdown * 100) + "%"],
                      [
                        "Win rate",
                        stat?.win_rate != null
                          ? n(+stat.win_rate * 100) + "%"
                          : "—",
                      ],
                      ["Closed", a.closed],
                      [
                        "Last exit",
                        date(
                          ledger?.trades.find((v) => v.account === a.id)
                            ?.exit_time || 0,
                        ),
                      ],
                    ]}
                  />
                </Panel>
              </Link>
            );
          })}
        {id && <Equity id={id} />}
      </div>
      {!accounts.length && <Empty label="Accounts unavailable" />}
      {id && (
        <>
          <Positions id={id} />
          <History id={id} />
        </>
      )}
    </>
  );
}
export function Compare({ brief = false }: { brief?: boolean }) {
  const x = useStore("live"),
    { n } = useUI(),
    study = useStore("ledger")?.study || [];
  return (
    <Panel title="Strategy comparison" to={brief ? "/strategies" : undefined}>
      {!brief && (
        <p>
          Historical simulation · Development only / Forward paper trading ·
          Independent accounts, 0.5% risk, 3 slots
        </p>
      )}
      <Grid
        head={[
          "Account",
          "Strategy",
          "Equity",
          "Forward %",
          "Closed",
          ...(brief
            ? []
            : [
                "Model",
                "SL ATR",
                "TP R",
                "Hold (min)",
                "Cost cap",
                "Historical simulation %",
                "Historical trades",
              ]),
        ]}
        rows={(x?.accounts || []).map((a) => {
          const v = study.find(
            (r) => r.entry === a.entry && r.policy === a.policy,
          );
          return [
            <Link key="link" href={"/paper/" + a.id}>
              #{a.id} ↗
            </Link>,
            strategy(a),
            n(a.equity),
            n((a.equity - 1000) / 10),
            a.closed,
            ...(brief
              ? []
              : [
                  a.entry === "E1" ? "M0 · Expanding" : "M3 · 36 months",
                  v?.sl,
                  v?.tp,
                  v?.hold,
                  v?.cap ? v.cap + "R" : "—",
                  v ? n(v.total * 100) : "—",
                  v?.trades,
                ]),
          ];
        })}
      />
    </Panel>
  );
}
function Bars({ rows }: { rows: [string, number][] }) {
  const { n } = useUI(),
    max = Math.max(0.0001, ...rows.map((r) => Math.abs(r[1])));
  return (
    <div className="bars">
      {rows.map(([k, v]) => (
        <div key={k}>
          {k}
          <i
            style={{
              width: (Math.abs(v) / max) * 55 + "%",
              background: v < 0 ? "var(--down)" : "var(--up)",
            }}
          />
          {n(v, 3)}
        </div>
      ))}
    </div>
  );
}
export function Performance({ a }: { a: Account }) {
  const { n } = useUI(),
    ledger = useStore("ledger"),
    summary = useStore("summary").filter((v) => v.account === a.id),
    stat = summary.find((v) => v.period === "all"),
    rows = ledger?.equity.filter((v) => v.id === a.id) || [],
    trades = ledger?.trades.filter((v) => v.account === a.id) || [];
  const wins = trades.filter((r) => r.net > 0),
    loss = trades.filter((r) => r.net < 0);
  const mean = (r: Trade[]) => r.reduce((v, b) => v + b.net, 0) / r.length;
  let streak = 0,
    run = 0;
  for (const v of trades) {
    run = v.net < 0 ? run + 1 : 0;
    streak = Math.max(run, streak);
  }
  const daily = (ledger?.daily || []).filter((v) => v.id === a.id);
  const complete = daily.filter((v) => v.t % 86400000 >= 86340000);
  const returns = complete
    .slice(1)
    .flatMap((r, i) =>
      r.t - complete[i].t === 86400000
        ? [r.equity / complete[i].equity - 1]
        : [],
    );
  const avg = returns.reduce((a, b) => a + b, 0) / returns.length;
  const ratio = (down: boolean) => {
    const sd = Math.sqrt(
      returns.reduce((a, b) => a + (down ? Math.min(b, 0) : b - avg) ** 2, 0) /
        returns.length,
    );
    return returns.length >= 30 && sd > 0 ? n(avg / sd) : "—";
  };
  const fields: [string, ReactNode][] = [
    ["Total return", n((a.equity - 1000) / 10) + "%"],
    ["Profit factor", n(stat?.profit_factor)],
    ["Sharpe / Sortino · daily", ratio(false) + " / " + ratio(true)],
    ["Max drawdown", n(100 * a.max_dd) + "%"],
    [
      "Win rate",
      stat?.win_rate != null ? n(100 * Number(stat.win_rate)) + "%" : "—",
    ],
    ["Avg win / loss", n(mean(wins)) + " / " + n(mean(loss))],
    ["Expectancy", n(stat?.expectancy)],
    ["Total trades", a.closed],
    ["Loss streak (fills)", trades.length ? streak : "—"],
  ];
  return (
    <>
      <p className="warn">
        Forward paper trading · Unannualized ratios require 30 full UTC daily
        returns. Distributions use up to 5,000 recent fills.
      </p>
      <div className="two">
        <Equity id={a.id} />
        <Panel title="Performance">
          <Fields rows={fields} />
        </Panel>
      </div>
      <div className="cards">
        {["Daily PnL", "Cumulative PnL", "Drawdown"].map((k, i) => (
          <Panel key={k} title={k}>
            {rows.length > 1 ? (
              <Spark
                large
                values={rows.map(
                  (v) => [v.daily_pnl, v.equity - 1000, v.drawdown * 100][i],
                )}
              />
            ) : (
              <Empty label="Insufficient samples" />
            )}
          </Panel>
        ))}
        <Panel title="Trading costs">
          <Bars
            rows={[
              ["Commission", a.commission],
              ["Spread", a.spread],
              ["Slippage", a.slippage],
            ]}
          />
        </Panel>
        {trades.length > 0 && (
          <>
            <Panel title="Win / loss">
              <Bars
                rows={[
                  ["Win", wins.length],
                  ["Loss", loss.length],
                  ["Flat", trades.length - wins.length - loss.length],
                ]}
              />
            </Panel>
            <Panel title="Exit reason">
              <Bars
                rows={["TP", "SL", "TIMEOUT"].map((k) => [
                  k,
                  trades.filter((r) => r.reason === k).length,
                ])}
              />
            </Panel>
            <Panel title="Hold · minutes">
              <Bars
                rows={[60, 120, 240, 360].map((m, i) => [
                  String(m) + " or less",
                  trades.filter(
                    (v) =>
                      v.exit_time - v.entry_time <= m * 60000 &&
                      v.exit_time - v.entry_time > [0, 60, 120, 240][i] * 60000,
                  ).length,
                ])}
              />
            </Panel>
            <Panel title="Net · USDT">
              <Bars
                rows={pairs.map((k) => [
                  k,
                  trades
                    .filter((r) => r.symbol === k)
                    .reduce((a, r) => a + r.net, 0),
                ])}
              />
            </Panel>
          </>
        )}
        <Panel title="Monthly return · sampled equity">
          {daily.length ? (
            <div className="heat">
              {[
                ...new Set(
                  daily.map((r) => new Date(r.t).toISOString().slice(0, 7)),
                ),
              ].map((k) => {
                const sample = daily.filter((v) =>
                    new Date(v.t).toISOString().startsWith(k),
                  ),
                  i = daily.indexOf(sample[0]),
                  v =
                    100 *
                    (sample.at(-1)!.equity /
                      (daily[i - 1]?.equity ?? rows[0]?.equity) -
                      1);
                return (
                  <span
                    key={k}
                    style={{
                      background:
                        "color-mix(in srgb,currentColor " +
                        Math.min(45, 10 + Math.abs(v) * 5) +
                        "%,transparent)",
                    }}
                    className={v < 0 ? "down" : "up"}
                  >
                    {k} · {n(v)}% partial
                  </span>
                );
              })}
            </div>
          ) : (
            <Empty label="Insufficient samples" />
          )}
        </Panel>
      </div>
      <Compare brief />
    </>
  );
}
