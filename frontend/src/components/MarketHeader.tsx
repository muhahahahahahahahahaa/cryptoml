type Props = { error?: boolean; updated?: number; live: boolean; offline: boolean };

export function MarketHeader({ error, updated, live, offline }: Props) {
  const time = updated ? new Date(updated).toLocaleTimeString("en-GB") : "";
  return (
    <>
      <header><b><em>▥</em> CryptoML</b><small>Binance Spot · USDT</small></header>
      <section>
        <h1>Крипто ханш</h1>
        <small className={live ? "up" : undefined}>
          {error ? "Ханш шинэчлэгдсэнгүй" : live ? "● Шууд" : offline ? "Дахин холбогдож байна…" : "Холбогдож байна…"} {time}
        </small>
      </section>
    </>
  );
}
