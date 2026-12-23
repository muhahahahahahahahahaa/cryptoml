"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, ReactNode, ReactElement } from "react";
import {
  Activity,
  LayoutDashboard,
  ChartCandlestick,
  PanelLeft,
  Settings,
  Search,
  Bell,
  Maximize,
  Wallet,
  ArrowUpRight,
  Layers,
  History,
  Cpu,
  BrainCircuit,
  Globe,
  BarChart3,
  SlidersHorizontal,
  ScanLine,
  Menu,
  X,
  ChevronDown,
  Radio,
  ShieldCheck,
} from "lucide-react";
import { pairs, strategy } from "./lib/core";
import { useManager, useStore, set, useUI, useStatus } from "./lib/store";
export const links: [string, string, typeof Activity][] = [
  ["", "Dashboard", LayoutDashboard],
  ["markets", "Markets", Globe],
  ["trade", "Trading Terminal", ChartCandlestick],
  ["signals", "AI Signals", Radio],
  ["analysis", "Market Analysis", ScanLine],
  ["models", "AI Models", Cpu],
  ["paper", "Accounts", Wallet],
  ["positions", "Positions", Layers],
  ["history", "Trade History", History],
  ["performance", "Performance", BarChart3],
  ["strategies", "Strategies", SlidersHorizontal],
  ["health", "System Health", Activity],
  ["settings", "Settings", Settings],
];
export const route = (s: string) => "/trade/" + s;
export function Coin({ s }: { s: string }) {
  const i = pairs.indexOf(s);
  return (
    <span
      className="coin"
      style={{
        background: [
          "#f59b23",
          "#627eea",
          "#edb820",
          "#7653cc",
          "#455367",
          "#b29845",
          "#df5336",
        ][i],
      }}
    >
      {["₿", "♦", "◈", "≡", "X", "Ð", "S"][i]}
    </span>
  );
}
export function Pair({ s }: { s: string }) {
  return (
    <span className="pair">
      <Coin s={s} />
      {s.slice(0, -4)}
      <small>/USDT</small>
    </span>
  );
}
export function Badge({ v }: { v: string }) {
  return (
    <span
      className={
        "badge " +
        (/^(READY|LONG|Online|Connected)$/.test(v)
          ? "up"
          : /STALE|ERROR|DISCONNECTED|Offline|BLOCKED/.test(v)
            ? "down"
            : "warn")
      }
    >
      {v?.replaceAll("_", " ")}
    </span>
  );
}
export function Panel({
  title,
  to,
  action,
  children,
  cls = "",
}: {
  title: string;
  to?: string;
  action?: ReactNode;
  children: ReactNode;
  cls?: string;
}) {
  const { t } = useUI();
  return (
    <section className={"panel " + cls}>
      <div className="heading">
        <h2>{t(title)}</h2>
        {action}
        {to && (
          <Link title={title} href={to}>
            <ArrowUpRight size={16} />
          </Link>
        )}
      </div>
      {children}
    </section>
  );
}
export function Empty({ label }: { label: string }) {
  const { t } = useUI();
  return (
    <div className="empty">
      <Layers size={18} />
      {t(label)}
    </div>
  );
}
export function AccountPicker() {
  const x = useStore("live"),
    p = useStore("pref");
  return (
    <select
      aria-label="Paper account"
      value={p.account}
      onChange={(e) => set({ account: +e.target.value })}
    >
      {x?.accounts.map((a) => (
        <option key={a.id} value={a.id}>
          #{a.id} · {strategy(a)}
        </option>
      )) ?? <option>—</option>}
    </select>
  );
}
export function Drawer({
  children,
  close,
}: {
  children: ReactNode;
  close: () => void;
}) {
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") close();
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [close]);
  return (
    <div className="shade" onClick={close}>
      <aside
        className="drawer"
        role="dialog"
        aria-modal
        onClick={(e) => e.stopPropagation()}
      >
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
        {children}
      </aside>
    </div>
  );
}
export function Fields({ rows }: { rows: [string, ReactNode][] }) {
  const { t } = useUI();
  return (
    <div className="fields">
      {rows.map(([k, v]) => (
        <div key={k}>
          <span>{t(k)}</span>
          <b>{v ?? "—"}</b>
        </div>
      ))}
    </div>
  );
}
export function Grid({
  head,
  rows,
  empty = "No records",
  sort = false,
}: {
  head: string[];
  rows: ReactNode[][];
  empty?: string;
  sort?: boolean;
}) {
  const { t } = useUI();
  const [order, change] = useState([-1, 1]);
  function value(n: ReactNode): string {
    if (!n || typeof n !== "object") return String(n ?? "");
    if (Array.isArray(n)) return n.map(value).join("");
    const p = (
      n as ReactElement<{ children: ReactNode; s?: string; v?: string }>
    ).props;
    return p?.s || p?.v || value(p?.children);
  }
  const [col, dir] = order;
  const list =
    col < 0
      ? rows
      : rows.slice().sort((a, b) => {
          const x = value(a[col]),
            y = value(b[col]),
            num = (v: string) => Number(v.replace(/[%,$]/g, ""));
          return (
            dir *
            (num(x) - num(y) ||
              x.localeCompare(y, undefined, { numeric: true }))
          );
        });
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {head.map((k, i) => (
              <th key={i}>
                {sort ? (
                  <button onClick={() => change([i, col === i ? -dir : 1])}>
                    {t(k)} {col === i ? (dir === 1 ? "↑" : "↓") : "↕"}
                  </button>
                ) : (
                  t(k)
                )}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {list.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => (
                <td key={j}>{cell ?? "—"}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && <Empty label={empty} />}
    </div>
  );
}
export function Spark({
  values,
  large = false,
  color,
}: {
  values: number[];
  large?: boolean;
  color?: string;
}) {
  if (values.length < 2) return <>—</>;
  const min = Math.min(...values),
    span = Math.max(...values) - min,
    points = values
      .map((v, i) =>
        [
          (i * 200) / (values.length - 1),
          span ? 46 - (42 * (v - min)) / span : 25,
        ].join(","),
      )
      .join(" ");
  return (
    <svg
      className={large ? "largeSpark" : "spark"}
      viewBox="0 0 200 50"
      preserveAspectRatio="none"
      style={{
        color:
          color || (values.at(-1)! >= values[0] ? "var(--up)" : "var(--down)"),
      }}
    >
      <polygon
        fill="currentColor"
        opacity=".08"
        points={"0,50 " + points + " 200,50"}
      />
      <polyline
        vectorEffect="non-scaling-stroke"
        strokeWidth="1.6"
        stroke="currentColor"
        fill="none"
        points={points}
      />
    </svg>
  );
}
function Top({ toggle, s }: { toggle: () => void; s: string }) {
  const { p, date, t } = useUI(),
    x = useStore("live"),
    clock = useStore("clock"),
    status = useStatus(),
    router = useRouter(),
    error = useStore("error");
  const [pop, show] = useState(""),
    [q, query] = useState("");
  return (
    <>
      <header>
        <button aria-label="Toggle sidebar" onClick={toggle}>
          <Menu />
        </button>
        <button className="find" onClick={() => show("search")}>
          <Search />
          <Pair s={s} />
          <small>Spot</small>
          <ChevronDown />
        </button>
        <span className="spacer" />
        <span className="desktop">
          {x?.health.connected && status !== "DISCONNECTED" ? (
            <span className={status === "STALE" ? "warn" : "up"}>● Stream</span>
          ) : status === "CONNECTING" ? (
            "Connecting"
          ) : (
            "○ Offline"
          )}{" "}
          · {date(x?.health.heartbeat || 0).slice(-8)}
        </span>
        <span className="desktop">
          <BrainCircuit size={15} /> AI <Badge v={status} />
        </span>
        <strong className="paper">
          <ShieldCheck /> PAPER
        </strong>
        <button
          className="desktop"
          onClick={() =>
            set({ zone: p.zone === "UTC" ? "Asia/Ulaanbaatar" : "UTC" })
          }
        >
          {date(clock).slice(-8)} {p.zone === "UTC" ? "UTC" : "ULAT"}
        </button>
        <button aria-label="Notifications" onClick={() => show("bell")}>
          <Bell />
        </button>
        <button
          className="desktop"
          aria-label="Fullscreen"
          onClick={() =>
            document.fullscreenElement
              ? document.exitFullscreen()
              : document.documentElement.requestFullscreen()
          }
        >
          <Maximize />
        </button>
        <Link title="Settings" href="/settings">
          <Settings />
        </Link>
      </header>
      {(error || status === "DISCONNECTED" || status === "STALE") && (
        <div className="warning">
          {error || status} · {t("System Health")} · Last snapshot only
        </div>
      )}
      {pop && (
        <Drawer close={() => show("")}>
          {pop === "search" ? (
            <>
              <input
                autoFocus
                placeholder={t("Search")}
                value={q}
                onChange={(e) => query(e.target.value)}
              />
              {pairs
                .filter((k) => k.includes(q.toUpperCase()))
                .map((k) => (
                  <button
                    className="pick"
                    key={k}
                    onClick={() => {
                      set({ symbol: k });
                      show("");
                      query("");
                      if (location.pathname.startsWith("/trade/"))
                        router.push(route(k));
                    }}
                  >
                    <Pair s={k} />
                  </button>
                ))}
            </>
          ) : (
            <>
              <h2>Notifications</h2>
              <Badge v={status} />
              <p>
                {error || "Paper only · " + date(x?.health.last_event || 0)}
              </p>
              <Link href="/health" onClick={() => show("")}>
                {t("System Health")} →
              </Link>
            </>
          )}
        </Drawer>
      )}
    </>
  );
}
export function useSymbol() {
  const path = usePathname(),
    p = useStore("pref");
  return path.startsWith("/trade/") && pairs.includes(path.split("/")[2])
    ? path.split("/")[2]
    : p.symbol;
}
export function Shell({ children }: { children: ReactNode }) {
  useManager();
  const { p, t } = useUI(),
    s = useSymbol(),
    path = usePathname(),
    [open, menu] = useState(false);
  useEffect(() => {
    document.documentElement.lang = p.lang;
    document.documentElement.dataset.theme = p.theme;
    document.documentElement.style.setProperty("--up", p.up);
    document.documentElement.style.setProperty("--down", p.down);
  }, [p]);
  return (
    <div
      className={[
        "shell",
        p.collapsed ? "mini" : "",
        open ? "opened" : "",
        p.compact ? "compact" : "",
      ].join(" ")}
    >
      {open && (
        <button
          aria-label="Close menu"
          className="veil"
          onClick={() => menu(false)}
        />
      )}
      <nav>
        <div className="brand">
          <svg viewBox="0 0 36 36" width="33">
            <path
              d="M29 10 18 4 5 11v14l13 7 12-7"
              stroke="#9478ff"
              strokeWidth="4"
              fill="none"
            />
            <path
              d="m10 22 6-7 5 5 10-11"
              fill="none"
              stroke="#56d4ff"
              strokeWidth="3"
            />
            <circle cx="30" cy="9" r="3" fill="white" />
          </svg>
          <b>
            Crypto<span>ML</span>
          </b>
        </div>
        {links.map(([k, label, Icon], i) => (
          <div key={k}>
            {[0, 3, 6, 11].includes(i) && (
              <h4>
                {t(
                  (
                    {
                      0: "Overview",
                      3: "Intelligence",
                      6: "Paper Trading",
                      11: "System",
                    } as Record<number, string>
                  )[i],
                )}
              </h4>
            )}
            <Link
              title={t(label)}
              onClick={() => menu(false)}
              className={path.split("/")[1] === k ? "current" : ""}
              href={k === "trade" ? route(s) : "/" + k}
            >
              <Icon />
              <span>{t(label)}</span>
            </Link>
          </div>
        ))}
        <button
          className="collapse"
          title="Collapse navigation"
          onClick={() => set({ collapsed: !p.collapsed })}
        >
          <PanelLeft />
          <span>Collapse</span>
        </button>
      </nav>
      <div className="body">
        <Top
          s={s}
          toggle={() =>
            innerWidth < 960 ? menu(!open) : set({ collapsed: !p.collapsed })
          }
        />
        <main>{children}</main>
      </div>
    </div>
  );
}
