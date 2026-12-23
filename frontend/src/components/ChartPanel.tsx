import type { Quote } from "@/types/market";
import { formatPrice } from "@/utils/formatPrice";
import { PriceChange } from "./PriceChange";
import { coins, ranges } from "@/config/market";
import type { Candle } from "@/types/market";
import { CandlestickChart } from "./CandlestickChart";
import { RangeSelector } from "./RangeSelector";
import { MarketStats } from "./MarketStats";

type Props = {
  selected: number;
  range: number;
  onRangeChange: (index: number) => void;
  quote?: Quote;
  candles?: Candle[];
  error?: boolean;
};

export function ChartPanel({ selected, range, onRangeChange, quote, candles, error }: Props) {
  const [symbol, name] = coins[selected];
  return (
    <div className="panel">
      <section>
        <h2>{name} <small>{symbol}/USDT</small></h2>
        <RangeSelector selected={range} onSelect={onRangeChange} />
      </section>
      <h1>{formatPrice(quote?.lastPrice)} <PriceChange quote={quote} /> <small>24 цаг</small></h1>
      <small>1 лаа = {ranges[range][1]}</small>
      {candles ? (
        <CandlestickChart key={symbol + range} data={candles} />
      ) : (
        <div className="empty">{error ? "График алга" : "График уншиж байна…"}</div>
      )}
      <MarketStats quote={quote} />
    </div>
  );
}
