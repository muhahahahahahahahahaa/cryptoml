export const pairs = "BTC ETH BNB SOL XRP DOGE SHIB"
  .split(" ")
  .map((k) => k + "USDT");
export const intervals: Record<string, number> = {
  "1m": 1,
  "5m": 5,
  "15m": 15,
  "30m": 30,
  "1h": 60,
  "4h": 240,
  "1d": 1440,
  "1w": 10080,
  "1M": 43200,
};
export const floor = 1796083200000;
export type Bar = {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  delta?: number;
  partial?: boolean;
  end: number;
};
export type Quote = {
  last_received: number;
  last: number;
  bid: number;
  ask: number;
  received: number;
  event_time: number;
  minute: number;
  open: number;
  spread: number;
};
export type Position = {
  account: number;
  symbol: string;
  price: number;
  mark: number;
  qty: number;
  target: number;
  stop: number;
  risk: number;
  opened: number;
  deadline: number;
  unresolved: boolean;
  entry_fee: number;
};
export type Account = {
  id: number;
  entry: string;
  policy: string;
  equity: number;
  cash: number;
  daily_pnl: number;
  realized: number;
  drawdown: number;
  max_dd: number;
  closed: number;
  halt: boolean;
  positions: Record<string, Position>;
  commission: number;
  spread: number;
  slippage: number;
};
export type Trade = {
  account: number;
  symbol: string;
  entry: number;
  exit: number;
  entry_time: number;
  exit_time: number;
  qty: number;
  fees: number;
  net: number;
  realized_r: number;
  reason: string;
  spread: number;
  mode: string;
};
export type Signal = {
  account: number;
  symbol: string;
  decision: string;
  active: boolean;
  decision_timestamp: number;
  entry_valid_until: number;
  entry_policy: string;
  exit_policy: string;
  model_name: string;
  feature_quality: string;
  model_freshness: string;
  rejection_reason: string;
  signal_id: string;
} & Record<string, string | number | boolean | null>;
export type Health = {
  mode: string;
  connected: boolean;
  state: string;
  fresh: boolean;
  stage: string;
  offset_ms: number;
  heartbeat: number;
  last_event: number;
  closed: number;
  progress: Record<
    string,
    { counts: Record<string, number>; required: number; ready: boolean }
  >;
  thresholds: Record<
    string,
    { cut: number; scores: number; minimum: number; prior_days: number }
  >;
};
export type Snapshot = {
  health: Health;
  markets: Record<string, Quote>;
  accounts: Account[];
  positions: Position[];
  recommendations: Signal[];
  predictions: { model: string; predicted_at: number; duration_ms: number }[];
};
export type Stats = {
  tick: number;
  change: number;
  high: number;
  low: number;
  volume: number;
  quote: number;
  points: number[];
  end: number;
};
export type Model = {
  model: string;
  version: string;
  columns: string[];
  cutoff: number;
  age_days: number;
  status: string;
  prior_rows: number;
};
export type Study = {
  entry: string;
  policy: string;
  total: number;
  sl: number;
  tp: number;
  hold: number;
  cap: number;
  trades: number;
  win: number;
};
export type Ledger = {
  mode: string;
  daily: { id: number; t: number; equity: number }[];
  trades: Trade[];
  equity: {
    id: number;
    time: number;
    equity: number;
    drawdown: number;
    daily_pnl: number;
  }[];
  study: Study[];
  counts: Record<string, number>;
};
export function digits(s: string, tick?: number) {
  return tick
    ? Math.max(0, Math.ceil(-Math.log10(tick)))
    : ((
        {
          SHIBUSDT: 8,
          DOGEUSDT: 5,
          XRPUSDT: 4,
          SOLUSDT: 2,
          BNBUSDT: 2,
        } as Record<string, number>
      )[s] ?? 2);
}
export function fmt(n: unknown, d = 2, locale = "en-US") {
  return typeof n === "number" && Number.isFinite(n)
    ? n.toLocaleString(locale, {
        maximumFractionDigits: d,
        minimumFractionDigits: d,
      })
    : "—";
}
export function normalize(rows: Bar[]) {
  return [
    ...new Map(
      rows
        .filter(
          (b) =>
            b.time >= floor &&
            b.time % 60000 === 0 &&
            b.low > 0 &&
            b.low <= Math.min(b.open, b.close) &&
            b.high >= Math.max(b.open, b.close) &&
            b.volume >= 0,
        )
        .map((b) => [b.time, b]),
    ).values(),
  ].sort((a, b) => a.time - b.time);
}
export function stamp(t: number, z = "UTC") {
  return t
    ? new Date(t).toLocaleString("en-GB", {
        month: "short",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        timeZone: z,
      })
    : "—";
}
export function envelope(x: {
  api_version: number;
  paper_only: boolean;
  data: unknown;
  as_of: number;
}) {
  if (
    x?.api_version !== 1 ||
    x.paper_only !== true ||
    x.data == null ||
    !Number.isFinite(x.as_of)
  )
    throw Error("API schema mismatch");
  return x.data;
}
export function snapshot(data: unknown) {
  const d = data as Snapshot;
  if (
    !d?.health?.state ||
    !d.markets ||
    !Array.isArray(d.accounts) ||
    !d.accounts.every((a) => Number.isFinite(a.equity) && a.positions) ||
    !Array.isArray(d.positions) ||
    !Array.isArray(d.predictions) ||
    !Array.isArray(d.recommendations) ||
    !d.recommendations.every((r) => pairs.includes(r.symbol) && r.paper_only)
  )
    throw Error("Snapshot schema mismatch");
  return d;
}
export function readiness(h?: Health) {
  return (
    !!h?.connected &&
    h.fresh &&
    h.state === "READY" &&
    pairs.every((s) => h.progress?.[s]?.ready)
  );
}
export function active(r: Signal, h?: Health) {
  return (
    readiness(h) &&
    r.active &&
    r.decision === "LONG" &&
    r.entry_valid_until >= h!.heartbeat + h!.offset_ms
  );
}
export function strategy(a: Account) {
  return a.entry + " + " + a.policy;
}
export const dictionary: Record<string, string> = {
  Dashboard: "Хяналтын самбар",
  Markets: "Зах зээл",
  "Trading Terminal": "Арилжааны терминал",
  "AI Signals": "AI дохио",
  "Market Analysis": "Зах зээлийн шинжилгээ",
  "AI Models": "AI загварууд",
  Accounts: "Дансууд",
  Positions: "Байрлалууд",
  "Trade History": "Арилжааны түүх",
  Performance: "Гүйцэтгэл",
  Strategies: "Стратегиуд",
  "System Health": "Системийн төлөв",
  Settings: "Тохиргоо",
  Overview: "Ерөнхий",
  Intelligence: "Шинжилгээ",
  "Paper Trading": "Виртуал арилжаа",
  System: "Систем",
  Equity: "Нийт хөрөнгө",
  Watchlist: "Ажиглах жагсаалт",
  "Daily PnL": "Өдрийн ашиг",
  "Total return": "Нийт өгөөж",
  "Available cash": "Бэлэн мөнгө",
  Drawdown: "Уналт",
  "Active signals": "Идэвхтэй дохио",
  "System status": "Системийн төлөв",
  "Open positions": "Нээлттэй байрлал",
  "Recent trades": "Сүүлийн арилжаа",
  "AI recommendations": "AI зөвлөмж",
  "Engine readiness": "Бэлтгэл",
  "Account equity": "Дансны хөрөнгө",
  "Strategy comparison": "Стратегийн харьцуулалт",
  Language: "Хэл",
  Theme: "Загвар",
  Timezone: "Цагийн бүс",
  Symbol: "Хос",
  Price: "Үнэ",
  Change: "Өөрчлөлт",
  Account: "Данс",
  Decision: "Шийдвэр",
  Strategy: "Стратеги",
  Indicators: "Индикатор",
  Search: "Хайх",
  "No open positions": "Нээлттэй байрлал алга",
  "No completed trades": "Хаагдсан арилжаа алга",
};
Object.assign(dictionary, {
  "Engine readiness": "Системийн бэлтгэл",
  "Paper account": "Виртуал данс",
  Market: "Зах зээл",
  Model: "Загвар",
  "Current price": "Одоогийн үнэ",
  "Decision time": "Шийдвэрийн цаг",
  Expires: "Дуусах хугацаа",
  Freshness: "Шинэчлэл",
  "Data quality": "Өгөгдлийн чанар",
  Reason: "Шалтгаан",
  Entry: "Оролт",
  "Stop loss": "Алдагдал хязгаарлах",
  "Take profit": "Ашиг авах",
  "Hold (min)": "Хугацаа (мин)",
  Quantity: "Тоо хэмжээ",
  Notional: "Дүн",
  "Risk budget": "Эрсдэлийн төсөв",
  Commission: "Шимтгэл",
  Spread: "Үнийн зөрүү",
  Slippage: "Гулсалт",
  High: "Дээд",
  Low: "Доод",
  Volume: "Хэмжээ",
  Age: "Нас",
  Chart: "График",
  Side: "Чиглэл",
  Status: "Төлөв",
  Risk: "Эрсдэл",
  Progress: "Явц",
  "Total PnL": "Нийт ашиг",
  Realized: "Хаагдсан ашиг",
  Unrealized: "Хаагдаагүй ашиг",
  "Risk used": "Ашигласан эрсдэл",
  "Win rate": "Ашигтай хувь",
  Closed: "Хаагдсан",
  "Last exit": "Сүүлчийн хаалт",
  Training: "Сургалт",
  Inputs: "Оролт",
  Version: "Хувилбар",
  Readiness: "Бэлэн байдал",
  Predictions: "Таамаглал",
  "Last prediction": "Сүүлийн таамаглал",
  "Feature engine": "Шинж тэмдэг тооцоолол",
  "Paper engine": "Туршилтын систем",
  "Last inference": "Сүүлийн тооцоо",
  "Next inference": "Дараагийн тооцоо",
  "Default symbol": "Үндсэн хос",
  "Default timeframe": "Үндсэн хугацаа",
  "Number format": "Тооны формат",
  Favorites: "Дуртай хосууд",
  compact: "Авсаархан",
  sound: "Дуут мэдэгдэл",
  notify: "Дэлгэцийн мэдэгдэл",
  flash: "Үнэ анивчих",
  up: "Өсөлт",
  down: "Бууралт",
  "Insufficient samples": "Мэдээлэл хангалтгүй",
  "No matching recommendations": "Тохирох зөвлөмж алга",
  "Profit factor": "Ашгийн харьцаа",
  "Max drawdown": "Хамгийн их уналт",
  "Total trades": "Арилжааны тоо",
  "Trading costs": "Арилжааны зардал",
  "Market structure": "Зах зээлийн бүтэц",
  "Chart patterns": "Графикийн дүрс",
  "Candlestick patterns": "Лааны хэлбэр",
  "Volume & volatility": "Хэмжээ ба хэлбэлзэл",
  All: "Бүгд",
  Gainers: "Өсөлттэй",
  Losers: "Бууралттай",
  Active: "Идэвхтэй",
  Expired: "Хугацаа дууссан",
  Rejected: "Татгалзсан",
});
export function translate(k: string, lang: string) {
  return lang === "mn" ? dictionary[k] || k : k;
}
