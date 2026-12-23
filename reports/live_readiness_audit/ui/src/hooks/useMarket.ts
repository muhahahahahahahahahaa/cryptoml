import { useEffect, useState } from "react";

type Snapshot<T> = { key: string; data?: T; updated?: number; error?: boolean };

export function useMarket<T>(path: string, fallback: boolean) {
  const [state, setState] = useState<Snapshot<T>>({ key: "" });
  const [retry, refresh] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      let failed = false;
      try {
        const response = await fetch(path, {
          signal: AbortSignal.any([controller.signal, AbortSignal.timeout(18000)]),
          cache: "no-store",
        });
        if (!response.ok) throw new Error(response.statusText);
        const data: T = await response.json();
        if (!controller.signal.aborted) setState({ key: path, data, updated: Date.now() });
      } catch {
        failed = true;
        if (!controller.signal.aborted) {
          setState(old => ({ ...(old.key === path ? old : {}), key: path, error: true }));
        }
      }
      if (!controller.signal.aborted && (fallback || failed)) timer = setTimeout(load, 30000);
    }
    load();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [path, fallback, retry]);

  return { ...(state.key === path ? state : {}), reload: () => refresh(n => n + 1) };
}
