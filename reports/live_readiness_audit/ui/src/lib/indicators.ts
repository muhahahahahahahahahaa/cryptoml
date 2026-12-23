import type { Bar } from "./core";
export const overlays = [
  "Volume",
  "SMA 20",
  "EMA 20",
  "EMA 50",
  "EMA 100",
  "EMA 200",
  "Bollinger",
  "VWAP",
  "Supertrend",
  "Ichimoku",
];
export const oscillators = [
  "RSI",
  "MACD",
  "ATR",
  "OBV",
  "ADX",
  "Stochastic",
  "MFI",
  "CMF",
  "CCI",
  "Volume Delta",
  "Volatility",
];
export const extra = ["Structure", "S/R", "Patterns", "Paper fills"];
export function compute(rows: Bar[], name: string): number[][] {
  const c = rows.map((b) => b.close),
    v = rows.map((b) => b.volume),
    h = rows.map((b) => b.high),
    l = rows.map((b) => b.low),
    p = c.map((x, i) => (x + h[i] + l[i]) / 3);
  const sum = (x: number[]) => x.reduce((a, b) => a + b, 0);
  function roll(x: number[], n: number, fn = (q: number[]) => sum(q) / n) {
    return x.map((_, i) => (i < n - 1 ? NaN : fn(x.slice(i - n + 1, i + 1))));
  }
  function ema(x: number[], n: number, a = 2 / (n + 1)) {
    let prev = NaN,
      count = 0,
      total = 0;
    return x.map((y) => {
      if (!Number.isFinite(y)) return NaN;
      count++;
      total += y;
      prev = count < n ? NaN : count === n ? total / n : prev + a * (y - prev);
      return prev;
    });
  }
  const smooth = (x: number[]) => ema(x, 14, 1 / 14);
  const tr = h.map((x, i) =>
    Math.max(
      x - l[i],
      Math.abs(x - (c[i - 1] ?? x)),
      Math.abs(l[i] - (c[i - 1] ?? x)),
    ),
  );
  const hi = (n: number) => roll(h, n, (q) => Math.max(...q)),
    lo = (n: number) => roll(l, n, (q) => Math.min(...q));
  const mid = (n: number) => {
    const a = lo(n);
    return hi(n).map((x, i) => (x + a[i]) / 2);
  };
  const ratio = (x: number[], y: number[]) =>
    x.map((a, i) => (100 * a) / (a + y[i]));
  const diff = c.map((x, i) => x - c[i - 1]);
  if (name.startsWith("EMA")) return [ema(c, +name.slice(4))];
  switch (name) {
    case "SMA 20":
      return [roll(c, 20)];
    case "Bollinger": {
      const m = roll(c, 20),
        d = roll(c, 20, (q) =>
          Math.sqrt(sum(q.map((x) => (x - sum(q) / 20) ** 2)) / 20),
        );
      return [m, m.map((x, i) => x + 2 * d[i]), m.map((x, i) => x - 2 * d[i])];
    }
    case "VWAP": {
      const den = roll(v, 20);
      return [
        roll(
          p.map((x, i) => x * v[i]),
          20,
        ).map((x, i) => x / den[i]),
      ];
    }
    case "ATR":
      return [smooth(tr)];
    case "RSI":
      return [
        ratio(
          smooth(diff.map((x) => Math.max(0, x))),
          smooth(diff.map((x) => Math.max(0, -x))),
        ),
      ];
    case "MACD": {
      const slow = ema(c, 26),
        a = ema(c, 12).map((x, i) => x - slow[i]),
        b = ema(a, 9);
      return [a, b, a.map((x, i) => x - b[i])];
    }
    case "OBV": {
      let a = 0;
      return [v.map((x, i) => (a += i ? Math.sign(diff[i]) * x : 0))];
    }
    case "Stochastic": {
      const a = lo(14),
        b = hi(14),
        k = c.map((x, i) => (100 * (x - a[i])) / (b[i] - a[i]));
      return [k, roll(k, 3)];
    }
    case "MFI": {
      const money = p.map((x, i) => Math.sign(x - p[i - 1]) * x * v[i]);
      return [
        ratio(
          roll(
            money.map((x) => Math.max(0, x)),
            14,
          ),
          roll(
            money.map((x) => Math.max(0, -x)),
            14,
          ),
        ),
      ];
    }
    case "CMF": {
      const a = roll(v, 20);
      return [
        roll(
          c.map((x, i) => v[i] * ((2 * x - h[i] - l[i]) / (h[i] - l[i]) || 0)),
          20,
        ).map((x, i) => x / a[i]),
      ];
    }
    case "CCI": {
      const a = roll(p, 20),
        d = roll(
          p,
          20,
          (q) => sum(q.map((x) => Math.abs(x - sum(q) / 20))) / 20,
        );
      return [p.map((x, i) => (x - a[i]) / (0.015 * d[i]))];
    }
    case "Volatility":
      return [
        roll(
          c.map((x, i) => Math.log(x / c[i - 1])),
          20,
          (q) => Math.sqrt(sum(q.map((x) => (x - sum(q) / 20) ** 2)) / 19),
        ),
      ];
    case "Volume Delta":
      return [rows.map((r) => r.delta ?? NaN)];
    case "Ichimoku": {
      const a = mid(9),
        b = mid(26),
        d = mid(52);
      return [
        a,
        b,
        a.map((_, i) => (a[i - 26] + b[i - 26]) / 2),
        d.map((_, i) => d[i - 26]),
      ];
    }
    case "Supertrend": {
      let u = Infinity,
        d = -Infinity,
        up = true;
      return [
        ema(tr, 10, 0.1).map((a, i) => {
          if (!isFinite(a)) return NaN;
          const m = (h[i] + l[i]) / 2;
          u = c[i - 1] > u ? m + 3 * a : Math.min(u, m + 3 * a);
          d = c[i - 1] < d ? m - 3 * a : Math.max(d, m - 3 * a);
          up = c[i] > u || (up && c[i] >= d);
          return up ? d : u;
        }),
      ];
    }
    case "ADX": {
      const b = h.map((x, i) => x - h[i - 1]),
        a = l.map((x, i) => l[i - 1] - x),
        plus = smooth(b.map((x, i) => (i ? (x > a[i] && x > 0 ? x : 0) : NaN))),
        minus = smooth(
          a.map((x, i) => (i ? (x > b[i] && x > 0 ? x : 0) : NaN)),
        );
      return [
        smooth(
          plus.map((x, i) => (100 * Math.abs(x - minus[i])) / (x + minus[i])),
        ),
      ];
    }
    default:
      return [];
  }
}
