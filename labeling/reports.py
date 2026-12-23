"""Decision-year statistics on independent hypothetical labels."""
import json
import numpy as np
import pandas as pd
from collectors.futures_features import REPORTS,read,feature
from .resume_labels import jobs,pending,commit
from .generate_labels import CONFIGS,KEYS,partition,OHLC,M

GROUP = ["market","symbol","direction","strategy_id","barrier_config_id","bars","year"]
FILES = ("entry_candidate_statistics","triple_barrier_statistics","strategy_outcomes",
         "trade_cost_impact","trade_excursions","ambiguous_trades","label_quality")

def statistics(r,name):
    year = pd.to_datetime(r.decision_time,unit="ms",utc=True).dt.year
    for y,g in r.groupby(year):
        a = g.iloc[0]
        total = len(g)
        valid = int(g.label.count())
        tp = int(g.label.eq(1).sum())
        sl = int(g.label.eq(-1).sum())
        timeout = int(g.label.eq(0).sum())
        amb,inc,inv = (int(g.exit_reason.eq(x).sum()) for x in ("ambiguous","incomplete","invalid"))
        if valid+amb+inc+inv!=total or tp+sl+timeout!=valid:
            raise ValueError("Count mismatch")
        def pct(n,d):
            return 100*n/d if d else None
        yield dict(market=a.market,symbol=a.symbol,direction=a.direction,strategy_id=name,
                   barrier_config_id=a.barrier_config_id,bars=a.bars,year=y,
                   total=total,eligible=int(g.entry_time.count()),resolved=valid,
                   tp=tp,sl=sl,timeout=timeout,ambiguous=amb,incomplete=inc,invalid=inv,
                   tp_percent=pct(tp,valid),sl_percent=pct(sl,valid),
                   sensitivity_n=valid+amb,conservative_tp_percent=pct(tp,valid+amb),
                   optimistic_tp_percent=pct(tp+amb,valid+amb),
                   gross_mean=g.gross_return.mean(),net_mean=g.net_return.mean(),
                   net_n=g.net_return.count(),net_median=g.net_return.median(),
                   matched_gross_mean=g.loc[g.net_return.notna(),"gross_return"].mean(),
                   gross_r=g.gross_r_multiple.mean(),net_r=g.net_r_multiple.mean(),
                   funding=g.funding_cost.mean(),commission=g.commission_cost.mean(),
                   spread=g.spread_cost.mean(),slippage=g.slippage_cost.mean(),
                   mfe_percent=g.mfe_percent.mean(),mae_percent=g.mae_percent.mean(),
                   mfe_r=g.mfe_r.mean(),mae_r=g.mae_r.mean(),
                   holding_minutes=g.loc[g.label.notna(),"holding_minutes"].mean())

def examples(r,name,minute):
    t,x = minute
    for reason,rows in r.groupby("exit_reason"):
        if reason=="invalid":
            continue
        observed = rows[rows.entry_time.notna()]
        a = (observed if len(observed) else rows).iloc[0]
        start = a.scheduled_entry_time
        end = a.exit_time if pd.notna(a.exit_time) else start+a.bars*15*M-1
        i,j = np.searchsorted(t,[start,end+1])
        record = a[["market","symbol","direction","entry_time","exit_time","exit_price","reference_entry_price",
                    "stop_loss","tp1","tp2","tp3","holding_minutes","gross_return","net_return","mfe_percent",
                    "mae_percent","exit_reason","decision_time"]]
        obj = json.loads(record.to_json(double_precision=15))
        obj["strategy_id"] = name
        obj["start"] = int(start)
        bars = []
        for k in range(i,j):
            if t[k]!=start+(k-i)*M or x[k,4]<=0:
                break
            bars.append([int(t[k]),*x[k,:4].tolist()])
        obj["bars"] = bars
        yield obj

def generate():
    rows,plots = [],[]
    for m,s in jobs():
        cols = ["open_time",*OHLC,"volume"]
        if m=="spot":
            from .generate_labels import audit
            x = pd.read_parquet(feature(s,"1m"),columns=cols)
            q = pd.read_parquet(audit(s,"1m"),columns=["valid"])
            x = x.loc[q.valid]
        else:
            x = read(s,"klines",cols)
        minute = x.open_time.to_numpy(),x[cols[1:]].to_numpy(float)
        del x
        for d in ([1] if m=="spot" else [1,-1]):
            for c in CONFIGS:
                r = pd.read_parquet(partition("outcomes",m,s,d,c.name))
                rows.extend(statistics(r,"baseline"))
                if c.bars==16:
                    plots.extend(examples(r,"baseline",minute))
                    a = pd.read_parquet(partition(m,m,s,d,"candidates"),columns=["strategy_id","outcome_row"])
                    for name,group in a.groupby("strategy_id"):
                        sub = r.iloc[group.outcome_row]
                        rows.extend(statistics(sub,name))
                        plots.extend(examples(sub,name,minute))
                del r
        del minute
        print("Reported",m,s,flush=True)
    df = pd.DataFrame(rows)
    counts = "total eligible resolved tp sl timeout ambiguous incomplete invalid".split()
    tables = [df[GROUP+counts],df,df[df.strategy_id!="baseline"],
              df[GROUP+"resolved net_n gross_mean matched_gross_mean net_mean net_median funding commission spread slippage".split()],
              df[GROUP+"resolved mfe_percent mae_percent mfe_r mae_r holding_minutes".split()],
              df[GROUP+counts+"tp_percent sensitivity_n conservative_tp_percent optimistic_tp_percent".split()],
              df[GROUP+counts+["net_n"]]]
    pairs = pending([REPORTS/(k+".csv") for k in FILES]+[REPORTS/"trade_label_examples.html"])
    for pair,table in zip(pairs,tables):
        table.to_csv(pair[0],index=False)
        if len(pd.read_csv(pair[0]))!=len(table):
            raise ValueError("Bad report")
    pairs[-1][0].write_text(HTML.replace("__ROWS__",json.dumps(plots,allow_nan=False,separators=(",",":"))),encoding="utf8")
    commit(pairs)
    print("Report groups",len(df),"examples",len(plots))


HTML = """<!doctype html><meta charset="utf-8"><title>CryptoML · Label explorer</title>
<style>body{background:#0b1725;color:#d9eff5;max-width:1220px;margin:auto;padding:22px;font:15px system-ui}
select,button{padding:8px;color:white;background:#203951;border:1px solid #486782;margin:4px}
canvas{width:100%;background:#101e30}p{line-height:1.7} small{color:#a8c2d9}</style>
<h2>CryptoML / Independent 16-bar examples</h2>
<div id="filters"></div><button id="prev">Previous</button><button id="next">Next</button>
<span id="count"></span><p id="title"></p><canvas id="plot" width="1200" height="490"></canvas>
<p id="stats"></p><small>Observed 1m candles · UTC · levels in native price units.
The last candle can include movement after exit. Touch times use the minute end as an upper bound.
Ambiguous and incomplete examples have no assumed exit price. Costs are hypothetical.</small>
<script>
const data=__ROWS__,el=id=>document.getElementById(id),ctx=el('plot').getContext('2d'),
 fields=['market','symbol','direction','strategy_id','exit_reason'],controls={};
let list=data,pos=0;
for(const k of fields){
 const s=controls[k]=document.createElement('select');s.add(new Option('All '+k,''));
 for(const v of [...new Set(data.map(x=>x[k]))].sort())s.add(new Option(v,v));
 el('filters').append(s);s.onchange=()=>{list=data.filter(r=>fields.every(j=>!controls[j].value||controls[j].value===r[j]));pos=0;draw()}
}
const fmt=x=>x==null?'NA':Number(x.toPrecision(8)),pct=x=>x==null?'NA':(100*x).toFixed(4)+'%',
 date=t=>t==null?'NA':new Date(t).toISOString();
function draw(){
 ctx.clearRect(0,0,1200,490);let r=list[pos];el('title').textContent=el('stats').textContent='';
 el('count').textContent=list.length?(pos+1)+' / '+list.length:'No matching examples';
 if(!r)return;
 el('title').textContent=fields.map(k=>r[k]).join(' · ')+'  |  '+date(r.entry_time)+' → '+date(r.exit_time);
 el('stats').textContent='Decision '+date(r.decision_time)+' · Holding min '+fmt(r.holding_minutes)+' · MFE % '+fmt(r.mfe_percent)+' · MAE % '+fmt(r.mae_percent)+' · Gross '+pct(r.gross_return)+' · Net '+pct(r.net_return);
 const bars=r.bars,levels=[['Entry',r.entry_time==null?null:r.reference_entry_price,'#ffdc77'],['SL',r.stop_loss,'#fc7e83'],['TP1',r.tp1,'#6edcbc'],['TP2',r.tp2,'#6edcbc'],['TP3',r.tp3,'#6edcbc']];
 let a=bars.flatMap(b=>[b[2],b[3]]).concat(levels.map(l=>l[1])).filter(Number.isFinite);
 let lo=Math.min(...a),hi=Math.max(...a),y=p=>455-420*(p-lo)/(hi-lo||1),step=980/Math.max(1,bars.length),x=i=>24+i*step;
 ctx.font='15px monospace';
 bars.forEach(([t,o,h,l,c],i)=>{ctx.fillStyle=c>=o?'#4dd8b6':'#ff808b';ctx.fillRect(x(i),y(h),1,Math.max(1,y(l)-y(h)));let w=Math.min(12,step*.65);ctx.fillRect(x(i)-w/2,y(Math.max(o,c)),w,Math.max(1,Math.abs(y(o)-y(c))))});
 for(let [k,p,color] of levels)if(p!=null){ctx.fillStyle=color;ctx.fillRect(15,y(p),990,1);ctx.fillText(k+' '+fmt(p),1012,y(p)+4)}
 for(let [i,p,k] of [[0,levels[0][1],'IN'],[bars.length-1,r.exit_price,'OUT']])if(p!=null){ctx.fillStyle='white';ctx.beginPath();ctx.arc(x(i),y(p),5,0,Math.PI*2);ctx.fill();ctx.fillText(k+' '+fmt(p),x(i)+6,y(p)-8)}
 if(!bars.length){ctx.fillStyle='white';ctx.fillText('Execution data unavailable',50,80)}
}
el('next').onclick=()=>{if(list.length)pos=(pos+1)%list.length;draw()};
el('prev').onclick=()=>{if(list.length)pos=(pos+list.length-1)%list.length;draw()};draw();
</script>"""

if __name__=="__main__":
    generate()

