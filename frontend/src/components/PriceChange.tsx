import type { Quote } from "@/types/market";

export function PriceChange({quote}:{quote?:Quote}){
  if(!quote) return <>—</>;
  const n=Number(quote.priceChangePercent);
  return <strong className={n<0?"down":"up"}>{n>0?"+":""}{n.toFixed(2)}%</strong>;
}
