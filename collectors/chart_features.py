"""Chart staging, diagnostics and lifecycle statistics."""
import time
import json
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.csv as csv
from contextlib import ExitStack

from analysis.chart_patterns import ChartStream,ChartConfig,FIELDS,PATTERNS,COLUMNS,FRAMES,STEPS
from analysis.indicators import indicators
from analysis.support_resistance import quality
from collectors.mtf_features import DATA,REPORTS,source_path,peak_mb,PAIRS
from collectors.resume_mtf import destinations,digest

CONFIG = ChartConfig()
ROOT = DATA/"chart_patterns"/"spot"
RESEARCH = DATA/"research"/"spot"
REPORT_FILES = [REPORTS/name for name in ("chart_pattern_statistics.csv","chart_pattern_events.parquet",
                "chart_pattern_quality.csv","chart_data_quality.csv","chart_pattern_examples.html")]
EVENT = pa.schema([(k,t) for t,names in (
    (pa.string(),"symbol market timeframe pattern_id pattern_name status"),
    (pa.int64(),"direction start_time end_time formation_time event_time confirmation_time invalidation_time duration duplicates volume_confirmation"),
    (pa.list_(pa.int64()),"pivot_times pivot_confirmations"),(pa.list_(pa.float64()),"pivot_prices upper lower"),
    (pa.float64(),"neckline breakout_level pattern_height quality atr fit consistency contraction"))
    for k in names.split()])


def source(symbol,tf):
    return destinations(symbol)[0] if tf=="15m" else source_path(symbol,tf)


def outputs(symbol,tf):
    files = [ROOT/symbol/(tf+".parquet")]
    if tf=="15m":
        files.extend(RESEARCH/symbol/("15m"+ext) for ext in (".parquet",".csv"))
    return files


def diagnose(symbol,tf,cutoff):
    path = source(symbol,tf)
    names = pq.read_schema(path).names[:49]
    f = pd.read_parquet(path,columns=names)
    reasons,gap = quality(f,tf,cutoff)
    gap[0] = False
    bad = (reasons==1)|(reasons==2)
    split = gap|bad|np.r_[False,bad[:-1]]
    flat = f.high==f.low
    # Replay identical formulas both ways to isolate discontinuity effects.
    changed = np.zeros(len(f),bool)
    counts = {}
    if split.any():
        raw = f[names[:10]]
        baseline = indicators(raw)
        for group,block in raw.groupby(split.cumsum(),sort=False):
            if group==0 or bad[block.index[0]]:
                continue
            reset = indicators(block.reset_index(drop=True))
            idx = block.index
            for k in names[10:]:
                mask = ~np.isclose(reset[k],baseline[k].iloc[idx],rtol=1e-10,atol=1e-14,equal_nan=True)
                if mask.any():
                    changed[idx] |= mask
                    counts[k] = counts.get(k,0)+int(mask.sum())
    return dict(symbol=symbol,timeframe=tf,rows=len(f),timestamp_invalid=int(bad.sum()),
                discontinuities=int(gap.sum()),flat_positive=int((flat&(f.volume>0)).sum()),
                flat_zero=int((flat&(f.volume==0)).sum()),valid_flat=int(((reasons==6)&(f.volume>=0)).sum()),
                excluded=int((reasons!=0).sum()),affected_rows=int(changed.sum()),
                affected_columns=json.dumps(counts,sort_keys=True))


def generate(symbol,tf,paths,cutoff,config=CONFIG):
    start = time.perf_counter()
    stream = ChartStream(symbol,tf,config,as_of_ms=cutoff)
    checked = 0
    with ExitStack() as stack:
        src = stack.enter_context(pq.ParquetFile(source(symbol,tf)))
        if len(src.schema_arrow)!=(196 if tf=="15m" else 124):
            raise ValueError("Source schema")
        log = stack.enter_context(pq.ParquetWriter(paths[-1],EVENT,compression="zstd"))
        for i,b in enumerate(src.iter_batches(32768,columns=None if tf=="15m" else FIELDS)):
            frame = b.select(FIELDS).to_pandas()
            extra,events = stream.update(frame)
            checked += int(extra.chart_pattern_count.count())
            if events:
                log.write_table(pa.Table.from_pylist(events,schema=EVENT))
            features = pa.Table.from_pandas(pd.concat([frame[["open_time","close_time"]],extra],axis=1),
                                             preserve_index=False)
            if not i:
                chart = stack.enter_context(pq.ParquetWriter(paths[0],features.schema,compression="zstd"))
                if tf=="15m":
                    empty = pd.concat([src.schema_arrow.empty_table().to_pandas(),extra.iloc[:0]],axis=1)
                    schema = pa.Schema.from_pandas(empty,preserve_index=False)
                    full = stack.enter_context(pq.ParquetWriter(paths[1],schema,compression="zstd",use_dictionary=False))
                    text = stack.enter_context(csv.CSVWriter(str(paths[2]),schema))
            chart.write_table(features)
            if tf=="15m":
                table = pa.Table.from_arrays(list(b.columns)+features.columns[2:],schema=schema)
                full.write_table(table)
                text.write_table(table)
    return dict(evaluated=checked,processing_seconds=time.perf_counter()-start,peak_ram_mib=peak_mb())


def statistics(symbol,tf,events,metrics):
    rows = []
    for name in PATTERNS:
        f = events[events.pattern_name==name]
        counts = f.status.value_counts()
        selected = f[f.status=="confirmed"]
        rows.append(dict(symbol=symbol,timeframe=tf,pattern=name,**metrics,
                         **{k:int(counts.get(k,0)) for k in ("forming","confirmed","invalidated","expired")},
                         duplicate_events_suppressed=int(counts.get("suppressed",0)),
                         detection_frequency=len(selected)/max(metrics["evaluated"],1),
                         average_quality=selected.quality.mean(),average_duration=selected.duration.mean(),
                         average_height_atr=(selected.pattern_height/selected.atr).mean(),
                         volume_confirmation_frequency=selected.volume_confirmation.mean()))
    return rows


def examples(symbol,tf,events):
    confirmed = events[events.status=="confirmed"]
    if confirmed.empty:
        return []
    bars = pd.read_parquet(source(symbol,tf),columns=["open_time","open","high","low","close"])
    picks = []
    for e in confirmed.sort_values("quality",ascending=False).drop_duplicates("pattern_name").itertuples():
        a,b = bars.open_time.searchsorted([e.start_time,e.confirmation_time])
        sample = bars.iloc[max(0,a-5):b]
        picks.append(dict(symbol=symbol,tf=tf,name=e.pattern_name,q=e.quality,step=STEPS[tf],
                          candles=sample.to_numpy().tolist(),upper=list(e.upper),lower=list(e.lower),
                          pivots=list(zip(e.pivot_times.tolist(),e.pivot_prices.tolist())),
                          level=e.breakout_level,d=int(e.direction)))
    return picks


def html(path,picks):
    path.write_text("""<!doctype html><meta charset="utf-8"><title>CryptoML | Confirmed charts</title>
<style>body{background:#0b1422;color:#ebf5ff;font:16px system-ui;margin:4%}select{padding:10px;background:#19314a;color:white;border:0;margin:4px}canvas{width:100%;background:#101f30}p{color:#9eb6cf}</style>
<h2>CryptoML · Confirmed patterns</h2>
<select id="symbol"></select><select id="pattern"></select><select id="pick"></select>
<p id="label"></p><canvas width="1400" height="620"></canvas>
<p>UTC · Gold circles mark pivots · Blue lines show pattern boundaries · Yellow marks the neckline or breakout side · Pink marks the buffered breakout · The final highlighted candle confirms the pattern.</p>
<script>const rows="""+json.dumps(picks,allow_nan=False)+""";
const [s,p,r]=document.querySelectorAll('select'),ctx=document.querySelector('canvas').getContext('2d');
function options(el,items){el.replaceChildren(...items.map(x=>new Option(x,x)))}
options(s,['All symbols',...new Set(rows.map(x=>x.symbol))]);
options(p,['All patterns',...new Set(rows.map(x=>x.name))]);
let data;
function filter(){data=rows.filter(x=>(!s.selectedIndex||x.symbol===s.value)&&(!p.selectedIndex||x.name===p.value));
options(r,data.map(x=>x.symbol+' · '+x.tf+' · '+x.name));draw()}
function draw(){
ctx.clearRect(0,0,1400,620);let e=data[r.selectedIndex],title=document.querySelector('#label');
if(!e){title.textContent='No observed confirmation for this selection';return}
let c=e.candles,w=1240/c.length,x=t=>35+((t-c[0][0])/e.step+.5)*w,
hi=Math.max(e.level,...c.map(b=>b[2])),lo=Math.min(e.level,...c.map(b=>b[3])),y=v=>550-500*(v-lo)/(hi-lo);
title.textContent=[e.symbol,e.tf,e.name,'Quality '+e.q.toFixed(3),'Confirmed '+new Date(c.at(-1)[0]+e.step).toISOString()].join('   /   ');
function line(a,b,u,v,color,width=1){ctx.strokeStyle=color;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(u,v);ctx.stroke()}
ctx.font='16px monospace';ctx.fillStyle='#91aabb';
for(let j=0;j<=5;j++){let v=lo+(hi-lo)*j/5;line(30,y(v),1275,y(v),'#233c51');ctx.fillText(v.toPrecision(7),1280,y(v))}
ctx.fillStyle='#e5cb4333';ctx.fillRect(1275-w,32,w,530);
for(let [t,o,h,l,k] of c){let color=k>=o?'#39ddba':'#ff686c';line(x(t),y(h),x(t),y(l),color,2);ctx.fillStyle=color;ctx.fillRect(x(t)-w*.32,Math.min(y(o),y(k)),w*.64,Math.max(1,Math.abs(y(o)-y(k))))}
let a=e.pivots[0][0],b=c.at(-1)[0];
for(let pair of [e.upper,e.lower]){let [m,i]=pair;line(x(a),y(m*a/e.step+i),x(b),y(m*b/e.step+i),pair===(e.d>0?e.upper:e.lower)?'#ffda63':'#62aeff',2)}
ctx.setLineDash([8,5]);line(35,y(e.level),1275,y(e.level),'#fc8ddb',2);ctx.setLineDash([]);
ctx.fillStyle='#ffda63';for(let [t,v] of e.pivots){ctx.beginPath();ctx.arc(x(t),y(v),6,0,7);ctx.fill()}
ctx.fillText(new Date(c[0][0]).toISOString(),35,595);ctx.fillText(new Date(b).toISOString(),1000,595)}
s.onchange=p.onchange=filter;r.onchange=draw;filter()</script>""",encoding="utf-8")

