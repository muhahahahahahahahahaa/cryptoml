import { useEffect, useState } from "react";
import type { Candle, Quote } from "@/types/market";

type Frame = {
  quotes: Record<string, Quote>;
  candles: Candle[];
  updated: number | null;
};

export function useLiveMarket(query: string): { frame?: Frame; offline?: boolean } {
  const [state, setState] = useState<{ query: string; frame?: Frame; offline?: boolean }>({ query: "" });

  useEffect(() => {
    let stopped = false;
    let socket: WebSocket;
    let retry: ReturnType<typeof setTimeout>;
    let watchdog: ReturnType<typeof setTimeout>;
    let delay = 1000;

    function connect() {
      const url = new URL("/api/live?" + query, window.location.href);
      url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
      socket = new WebSocket(url);
      watchdog = setTimeout(() => socket.close(), 15000);
      socket.onmessage = (event) => {
        if (stopped) return;
        clearTimeout(watchdog);
        watchdog = setTimeout(() => socket.close(), 15000);
        const frame: Frame = JSON.parse(event.data);
        if (frame.updated) {
          delay = 1000;
          setState({ query, frame });
        } else {
          setState({ query, offline: true });
        }
      };
      socket.onclose = () => {
        clearTimeout(watchdog);
        if (stopped) return;
        setState({ query, offline: true });
        retry = setTimeout(connect, delay);
        delay = Math.min(delay * 2, 30000);
      };
    }

    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
      clearTimeout(watchdog);
      socket.close();
    };
  }, [query]);

  return state.query === query ? state : {};
}

