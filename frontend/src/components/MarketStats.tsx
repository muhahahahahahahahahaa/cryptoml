import type { Quote } from "@/types/market";
import { formatPrice } from "@/utils/formatPrice";

export function MarketStats({ quote }: { quote?: Quote }) {
  return (<section className="stats">
          <div><small>Дээд · 24ц</small>{formatPrice(quote?.highPrice)}</div>
          <div><small>Доод · 24ц</small>{formatPrice(quote?.lowPrice)}</div>
          <div><small>Эргэлт · 24ц (USDT)</small>{quote?Number(quote.quoteVolume).toLocaleString("en-US",{notation:"compact"}):"—"}</div>
</section>);
}
