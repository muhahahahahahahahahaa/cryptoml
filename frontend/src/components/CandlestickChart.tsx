import { formatPrice } from "@/utils/formatPrice";
import { useState } from "react";
import type { Candle } from "@/types/market";

export function CandlestickChart({data}:{data:Candle[]}){
  const [index,hover]=useState<number>();
  const min=Math.min(...data.map(c=>c.low)),max=Math.max(...data.map(c=>c.high));
  const span=max-min || max*0.001;
  const step=800/data.length;
  const x=(i:number)=>(i+0.5)*step;
  const y=(v:number)=>250-(v-min)*230/span;
  const active=index===undefined?undefined:data[index];
  const days = (data.at(-1)!.time - data[0].time) / 86400000;
  const dateFormat = new Intl.DateTimeFormat("en-GB", days > 365
    ? { month: "2-digit", year: "2-digit" }
    : days > 4
      ? { day: "2-digit", month: "2-digit" }
      : { hour: "2-digit", minute: "2-digit" });
  return <div className="chart">
    <svg viewBox="0 0 800 270" preserveAspectRatio="none"
      onPointerLeave={()=>hover(undefined)}
      onPointerMove={e=>{
        const box=e.currentTarget.getBoundingClientRect();
        hover(Math.min(data.length-1,Math.floor((e.clientX-box.left)/box.width*data.length)));
      }}>
      {[20,77.5,135,192.5,250].map(v=><path key={v} d={"M0 "+v+"h800"} stroke="#273140" strokeDasharray="5 5"/>)}
      {active && <path d={"M"+x(index!)+" 0v270"} stroke="#8595ad" strokeDasharray="4 3"/>}
      {data.map((c,i)=>{
        const color=c.close>=c.open?"#49e3b3":"#ff7188";
        const top=y(Math.max(c.open,c.close));
        return <g key={c.time}>
          <line x1={x(i)} x2={x(i)} y1={y(c.high)} y2={y(c.low)}
            stroke={color} vectorEffect="non-scaling-stroke"/>
          <rect x={x(i)-step*.35} width={step*.7} y={top}
            height={Math.max(1,Math.abs(y(c.close)-y(c.open)))} fill={color}/>
        </g>
      })}
    </svg>
    <aside>{[4,3,2,1,0].map(i=><span key={i}>{formatPrice(min+i*span/4)}</span>)}</aside>
    <footer>{[0,1,2,3,4].map(i=>{
      const date=new Date(data[Math.round(i*(data.length-1)/4)].time);
      return <span key={i}>{days > 1 && days <= 4 && <>{date.getDate()}/{date.getMonth()+1}<br/></>}
        {dateFormat.format(date)}</span>
    })}</footer>
    {active && <output>
      {new Date(active.time).toLocaleString("mn-MN")}<br/>
      Нээлт {formatPrice(active.open)} · Дээд {formatPrice(active.high)}<br/>
      Доод {formatPrice(active.low)} · Хаалт {formatPrice(active.close)}
    </output>}
  </div>
}
