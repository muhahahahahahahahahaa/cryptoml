import type { Quote } from "@/types/market";
import { formatPrice } from "@/utils/formatPrice";
import { PriceChange } from "./PriceChange";
import { coins } from "@/config/market";

type Props = {
  quotes?: Record<string, Quote>;
  selected: number;
  onSelect: (index: number) => void;
};

export function CoinList({ quotes, selected, onSelect }: Props) {
  return (<nav>
        <div className="row"><span>Койн</span><span>Үнэ (USDT)</span><span>24 цаг</span></div>
        {coins.map(([s,n,icon,color],i)=>{
          const quote=quotes?.[s+"USDT"];
          return <button key={s} className="row" aria-pressed={selected===i} onClick={()=>onSelect(i)}>
            <span><i style={{background:color}}>{icon}</i>{s}<small>{n}</small></span>
            <span>{formatPrice(quote?.lastPrice)}</span><PriceChange quote={quote}/>
          </button>
        })}
      </nav>
  );
}
