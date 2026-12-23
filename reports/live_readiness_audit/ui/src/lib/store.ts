"use client";
import { useEffect, useSyncExternalStore } from "react";
import {
  Snapshot,
  pairs,
  Stats,
  Ledger,
  Model,
  envelope,
  snapshot,
  translate,
  active,
  fmt,
  digits,
  stamp,
} from "./core";
export type Features = Record<string, number | null>;
const defaults = {
  lang: "en",
  zone: "UTC",
  theme: "dark",
  locale: "en-US",
  collapsed: false,
  compact: false,
  flash: true,
  sound: false,
  notify: false,
  symbol: pairs[0],
  frame: "15m",
  account: 1,
  up: "#00c087",
  down: "#f6465d",
  ind: ["EMA 20", "EMA 50", "EMA 200", "Volume"],
  favorites: [pairs[0], pairs[1]],
};
export type Pref = typeof defaults;
type Data = {
  pref: Pref;
  live?: Snapshot;
  stats: Record<string, Stats>;
  features: Record<string, Features>;
  ledger?: Ledger;
  models: Record<string, Model>;
  rejections: Record<string, string | number>[];
  summary: Record<string, number | string>[];
  ws: string;
  http: string;
  error: string;
  clock: number;
};
const initial: Data = {
  pref: defaults,
  stats: {},
  features: {},
  models: {},
  rejections: [],
  summary: [],
  ws: "Connecting",
  http: "Connecting",
  error: "",
  clock: 0,
};
let data = initial;
const listeners = new Set<() => void>();
function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
  };
}
function patch(v: Partial<Data>) {
  data = { ...data, ...v };
  listeners.forEach((fn) => fn());
}
export function set(v: Partial<Pref>) {
  const pref = { ...data.pref, ...v };
  patch({ pref });
  localStorage.setItem("cryptoml.v1", JSON.stringify(pref));
}
export function useStore<K extends keyof Data>(k: K) {
  return useSyncExternalStore(
    subscribe,
    () => data[k],
    () => initial[k],
  );
}
export function useUI() {
  const p = useStore("pref"),
    stats = useStore("stats");
  return {
    p,
    t: (k: string) => translate(k, p.lang),
    n: (v: unknown, d = 2) => fmt(v, d, p.locale),
    price: (s: string, v: unknown) =>
      fmt(v, digits(s, stats[s]?.tick), p.locale),
    date: (v: number) => stamp(v, p.zone),
  };
}
const wsURL =
  process.env.NEXT_PUBLIC_WS_URL || "ws://127.0.0.1:8000/api/paper/ws";
export function useManager() {
  useEffect(() => {
    let done = false,
      socket: WebSocket | undefined,
      retry: ReturnType<typeof setTimeout>,
      attempt = 0,
      last = 0,
      lastFrame = 0,
      busy = false;
    const ctl = new AbortController();
    try {
      patch({
        pref: {
          ...defaults,
          ...JSON.parse(localStorage.getItem("cryptoml.v1") || "{}"),
        },
      });
    } catch {}
    async function read(path: string) {
      const res = await fetch(path.startsWith("/") ? path : "/api/" + path, {
        cache: "no-store",
        signal: AbortSignal.any([ctl.signal, AbortSignal.timeout(9000)]),
      });
      if (!res.ok) throw Error(path + " HTTP " + res.status);
      const x = await res.json();
      return path.startsWith("/") ? x : envelope(x);
    }
    function commit(x: Snapshot, asOf: number) {
      if (done || asOf <= lastFrame) return;
      const old = data.live;
      lastFrame = asOf;
      if (
        old &&
        x.recommendations.some(
          (r) =>
            active(r, x.health) &&
            !old.recommendations.some((o) => o.signal_id === r.signal_id),
        )
      ) {
        if (
          data.pref.notify &&
          "Notification" in window &&
          Notification.permission === "granted"
        )
          new Notification("CryptoML • PAPER signal");
        if (data.pref.sound) {
          const c = new AudioContext(),
            o = c.createOscillator();
          o.connect(c.destination);
          o.start();
          o.stop(c.currentTime + 0.1);
          o.onended = () => void c.close();
        }
      }
      patch({
        live: x,
        clock: Date.now(),
        error: "",
        ledger: data.ledger?.mode === x.health.mode ? data.ledger : undefined,
      });
    }
    async function recover() {
      if (done || busy) return;
      busy = true;
      const started = Date.now();
      try {
        const [
          health,
          markets,
          accounts,
          positions,
          recommendations,
          predictions,
        ] = await Promise.all(
          [
            "live/status",
            "live/markets",
            "paper/accounts",
            "paper/positions",
            "ai/recommendations",
            "ai/predictions",
          ].map(read),
        );
        if (!done) {
          patch({ http: "Online" });
          commit(
            snapshot({
              health,
              markets,
              accounts,
              positions,
              recommendations,
              predictions,
            }),
            started,
          );
        }
      } catch (e) {
        if (!done) patch({ http: "Offline", error: String(e) });
      } finally {
        busy = false;
      }
    }
    async function details() {
      const paths = [
        "/archive?kind=stats",
        "/archive?kind=ledger",
        "ai/models",
        "paper/rejections",
        "paper/performance",
        ...pairs.map((s) => "live/features/" + s),
      ];
      const results = await Promise.allSettled(paths.map(read));
      if (done) return;
      const [stats, ledger, models, rejections, performance, ...features] =
        results.map((r) => (r.status === "fulfilled" ? r.value : undefined));
      patch({
        stats: stats ?? data.stats,
        ledger:
          !data.live || ledger?.mode === data.live.health.mode
            ? ledger
            : undefined,
        models: models ?? data.models,
        rejections: rejections ?? data.rejections,
        summary: performance?.summary ?? data.summary,
        features: Object.fromEntries(
          pairs.map((s, i) => [
            s,
            features[i]?.values ?? data.features[s] ?? {},
          ]),
        ),
      });
    }
    function connect() {
      if (done) return;
      last = Date.now();
      const w = (socket = new WebSocket(wsURL));
      w.onopen = () => {
        if (!done) {
          patch({ ws: "Connected" });
          void recover();
        }
      };
      w.onmessage = (e) => {
        if (done) return;
        try {
          const msg = JSON.parse(e.data);
          const d = snapshot(envelope(msg));
          last = Date.now();
          attempt = 0;
          commit(d, msg.as_of);
        } catch {
          patch({ error: "WebSocket schema mismatch" });
          w.close();
        }
      };
      w.onclose = () => {
        if (done) return;
        patch({ ws: "Reconnecting" });
        void recover();
        retry = setTimeout(
          connect,
          Math.min(30000, 750 * 2 ** attempt++) + Math.random() * 400,
        );
      };
    }
    const start = setTimeout(() => {
      connect();
      void details();
      void recover();
    }, 0);
    const timer = setInterval(() => {
      patch({ clock: Date.now() });
      if (socket && Date.now() - last > 8000) socket.close();
    }, 1000);
    const poll = setInterval(() => {
      if (data.ws !== "Connected" || data.http !== "Online") void recover();
    }, 5000);
    const slow = setInterval(() => {
      void details();
      void recover();
    }, 30000);
    return () => {
      done = true;
      ctl.abort();
      socket?.close();
      clearTimeout(start);
      clearTimeout(retry);
      [timer, poll, slow].forEach(clearInterval);
    };
  }, []);
}
export function useStatus() {
  const x = useStore("live"),
    clock = useStore("clock"),
    ws = useStore("ws"),
    http = useStore("http");
  const h = x?.health;
  return !h
    ? http === "Offline"
      ? "DISCONNECTED"
      : "CONNECTING"
    : !h.connected ||
        clock - h.heartbeat > 15000 ||
        (ws !== "Connected" && http === "Offline")
      ? "DISCONNECTED"
      : !h.fresh
        ? "STALE"
        : h.state;
}
