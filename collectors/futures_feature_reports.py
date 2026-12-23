"""Bounded offline diagnostics for verified USD-M snapshots."""
import json
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from analysis.chart_patterns import SUMMARY
from analysis.futures_features import FIELDS, runs
from collectors.futures_features import REPORTS, CFG, load
from collectors.verify_futures_features import journal, clocks
from collectors.resume_futures_features import pending, commit


def dependencies(i):
    if i<12:
        return ["oi_value" if i==1 else "oi"]
    if i<20:
        return ["funding_rate"]
    if i<30:
        return [["global_ls"],["global_ls"],["global_ls"],["top_account"],["top_account"],
                ["top_position"],["top_position"],["top_account","global_ls"],
                ["top_position","top_account"],["global_ls"]][i-20]
    if i<35:
        return ["spot_close"]
    if i<39:
        return [["mark"],["index"],["mark","index"],["mark","index"]][i-35]
    if i<42:
        return ["premium"]
    if i<45:
        return ["taker"]
    return {46:["spot_quote"],47:["spot_delta","spot_volume"]}.get(i,["spot_close"])


def reasons(name,missing,a):
    initial = gap = stale = warm = optional = 0
    deps = "Futures"
    if name in FIELDS:
        i = FIELDS.index(name)
        keys = dependencies(i)
        deps = "+".join(keys)
        valid = a[keys].notna().all(axis=1).to_numpy()
        breaks = a.segment.diff().ne(0).to_numpy(copy=True)
        rejected = np.zeros(len(a),bool)
        for k in keys:
            group = ("spot" if k.startswith("spot_") else "funding" if k=="funding_rate"
                     else k if k in ("mark","index","premium") else "metrics")
            rejected |= a[group+"_stale"].to_numpy()
            if group!="funding":
                breaks |= a[k+"_id"].diff().ne(0).to_numpy()
        stale = int(rejected.sum())
        initial = int((~np.maximum.accumulate(valid)&~rejected).sum())
        gap = int((~valid).sum())-initial
        if i in range(12,20):
            # A missing event statistic with a fresh rate needs history or has zero variance.
            new = a.funding_event_ms.ne(a.funding_event_ms.shift()) & valid
            segment = (new & a.funding_change.isna()).cumsum()
            count = new.groupby(segment).cumsum().to_numpy()
            warm = int((valid&missing&((i!=16)|(count<=CFG.funding_zscore_events))).sum())
        else:
            n = {2:1,3:4,4:16,5:96,6:CFG.oi_short_window,7:CFG.oi_long_window,8:1,9:2,11:1,
                 21:1,22:CFG.ratio_window,24:1,26:1,32:1,33:CFG.basis_window,34:CFG.basis_window,
                 40:1,41:CFG.premium_window,43:1,44:CFG.ratio_window,45:1,47:CFG.cvd_comparison_window-1,
                 48:CFG.correlation_window,49:CFG.volatility_window}.get(i,0)
            warm = int((valid&missing&(runs(valid,breaks)<=n)).sum())
    else:
        remaining = missing.copy()
        if name.startswith(("tf30m_","tf1h_","tf4h_")):
            deps = name.split("_")[0]
            absent = a[deps+"_end_ms"].isna().to_numpy() & missing
            initial = int(np.logical_and.accumulate(absent).sum())
            gap = int(absent.sum())-initial
            remaining &= ~absent
        if name in SUMMARY[3:] or any(x in name for x in ("support","resistance","last_swing","bars_since","vp_hvn","vp_lvn")):
            optional = int(remaining.sum())
        else:
            # Empirical leading NA per segment, not a theoretical minimum lookback.
            warm = int((remaining & ~pd.Series(~missing).groupby(a.segment).cummax().to_numpy()).sum())
    return dict(source=deps,unavailable_history=initial,source_gap_or_invalid=gap,
                stale_rejected=stale,future_violations=0,warmup_rows=warm,optional_event_na=optional,
                other_undefined=int(missing.sum())-initial-gap-warm-optional)


def statistics(s,path,a):
    cols = pq.read_schema(path).names
    d = pd.to_datetime(a.decision_ms,unit="ms",utc=True)
    for i in range(0,len(cols),32):
        block = pd.read_parquet(path,columns=cols[i:i+32])
        for name in block:
            x = block[name].to_numpy(float,na_value=np.nan)
            missing = ~np.isfinite(x)
            y = x[~missing]
            ix = np.flatnonzero(~missing)
            row = dict(symbol=s,feature=name,total_rows=len(x),valid_rows=len(y),
                       missing_percent=100*missing.mean(),first_available=d.iloc[ix[0]] if len(y) else None,
                       last_available=d.iloc[ix[-1]] if len(y) else None,
                       leading_na=int(ix[0]) if len(y) else len(x),**reasons(name,missing,a))
            if len(y):
                row.update(mean=y.mean(),std=y.std(),minimum=y.min(),maximum=y.max(),
                           **dict(zip("p01 p05 p50 p95 p99".split(),np.percentile(y,[1,5,50,95,99]))))
            yield row

def example(path,a):
    x = pd.read_parquet(path,columns=["open","high","low","close","cvd","basis_percent","mark_index_spread"])
    for k in ["open","high","low","close"]:
        x[k] /= a.multiplier
    out = pd.concat([a.decision_ms,x[["open","high","low","close"]],a[["spot_close","oi","funding_rate",
                     "global_ls","top_account","top_position"]],x.cvd*a.multiplier,a.spot_cvd,
                     x.basis_percent,a.premium,x.mark_index_spread,a.segment,a.spot_close_id],axis=1)
    return out.loc[(np.arange(len(a))%24==0)|(np.arange(len(a))>=len(a)-672)].to_json(orient="values",double_precision=15)


def generate(products):
    stems = ["feature_statistics","feature_coverage","feature_quality","feature_redundancy",
             "research_eligibility","cross_market_statistics"]
    pairs = pending([REPORTS/("futures_"+s+".csv") for s in stems]+
                    [REPORTS/"futures_alignment_audit.parquet",REPORTS/"futures_analysis_examples.html"])
    rows,quality,redundancy,masks,samples = [],[],[],[],{}
    writer = None
    try:
        for meta,files in products:
            s = meta["futures_symbol"]
            a = pd.read_parquet(files["alignment"])
            clocks(a,CFG)
            e = pd.read_parquet(files["eligible"])
            tab = pa.Table.from_pandas(pd.concat([a,e.drop(columns="decision_ms")],axis=1),preserve_index=False)
            if writer is None:
                writer = pq.ParquetWriter(pairs[-2][0],tab.schema,compression="zstd")
            writer.write_table(tab)
            j = load(journal(s))
            q = pd.read_parquet(files["quality15m"],columns=["valid"])
            quality.append(dict(symbol=s,rows=len(a),excluded=int((~q.valid).sum()),future_violations=0,
                                **{k:j[k] for k in ("peak_mib","elapsed","size_bytes","max_profile_relative_error")},
                                **{k:int(a[k].sum()) for k in a if k.endswith("_stale")}))
            for k in e.columns[1:]:
                masks.append(dict(symbol=s,mask=k,total=len(e),eligible=int(e[k].sum()),percent=100*e[k].mean()))
            path = files["research_enriched"]
            rows.extend(statistics(s,path,a))
            sample = pd.read_parquet(path,columns=list(FIELDS))
            corr = sample.corr(min_periods=2)
            for i,k in enumerate(FIELDS):
                for other in FIELDS[:i]:
                    redundancy.append(dict(symbol=s,feature=k,other=other,pearson=corr.loc[k,other],
                                      paired_rows=int((sample[k].notna()&sample[other].notna()).sum())))
            samples[s] = example(path,a)
            del a,tab,sample
            print("Reported",s,flush=True)
    finally:
        if writer is not None:
            writer.close()
    stats = pd.DataFrame(rows)
    cross = stats[stats.feature.isin(FIELDS[30:35]+FIELDS[45:])]
    if len(stats)!=316*len(products) or stats.other_undefined.min()<0 or (
            pq.read_metadata(pairs[-2][0]).num_rows!=sum(r["rows"] for r in quality)):
        raise ValueError("Report accounting")
    for pair,frame in zip(pairs,[stats,stats.loc[:,:"other_undefined"],quality,redundancy,masks,cross]):
        pd.DataFrame(frame).to_csv(pair[0],index=False)
        if len(pd.read_csv(pair[0]))!=len(frame):
            raise ValueError("Report write failed")
    payload = "{"+",".join(json.dumps(k)+":"+v for k,v in samples.items())+"}"
    pairs[-1][0].write_text(HTML.replace("__DATA__",payload),encoding="utf8")
    commit(pairs)


HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CryptoML | USD-M research</title>
<style>
body{background:#0b1422;color:#dfecf5;font:14px system-ui;margin:0 auto;max-width:1280px;padding:18px}
header{position:sticky;top:0;background:#0b1422;padding:10px 0;z-index:1}
input,select,button{background:#172942;color:white;border:1px solid #405676;padding:7px;border-radius:6px}
canvas{display:block;width:100%;touch-action:pan-y} small,p{color:#adc3d8}output{display:block;padding:8px 0}
</style><h2>CryptoML &nbsp; / &nbsp; USD-M · 15m</h2>
<p>Observed candles at UTC decision times. Every 24th row plus the latest 672 rows.
Wide ranges are thinned. Dots are individual samples. NA means unavailable.
CVD resets independently per venue. Prices in USDT per token. OI in native units.</p>
<header><select id="symbol" aria-label="Contract"></select> From <input type=date id="start">
 to <input type=date id="end"> <button id="all">All</button> <button id="week">Last week</button>
<output id="info"></output></header><canvas id="plot" height="1080"></canvas>
<script>
const data=__DATA__, el=id=>document.getElementById(id), sym=el('symbol'), lo=el('start'), hi=el('end'),
 plot=el('plot'),ctx=plot.getContext('2d'),day=86400000,date=t=>new Date(t).toISOString().slice(0,10),
 labels=['','','','','Futures','Spot','Open interest','Funding','Global L/S','Top accounts','Top positions','Futures CVD','Spot CVD','Basis %','Premium','Mark − index'],
 panels=[[4,5],[6],[7],[8,9,10],[11],[12],[13],[14],[15]], colors=['#41d8bd','#ffc664','#a7a3ff'];
let rows=[],w=0,L=0,R=1;
for(const key in data)sym.add(new Option(key,key));
function reset(days){
 let x=data[sym.value],last=x[x.length-1][0];
 lo.value=date(days?last-(days-1)*day:x[0][0]);hi.value=date(last);range()
}
function range(){
 L=lo.valueAsNumber;R=hi.valueAsNumber+day;
 let x=data[sym.value].filter(r=>r[0]>=L&&r[0]<R),step=Math.max(1,Math.ceil(x.length/550));
 rows=x.filter((r,i)=>i%step===0||i===x.length-1);draw(rows.length-1)
}
const X=r=>12+(w-145)*(r[0]-L)/(R-L),fmt=x=>Number.isFinite(x)?Number(x.toPrecision(6)).toString():'NA';
function draw(i){
 w=plot.clientWidth;plot.width=w;ctx.font='12px monospace';let sel=rows[i];
 el('info').textContent=sel?new Date(sel[0]).toISOString()+' · '+rows.length+' samples · hover to inspect':'No observations';
 if(!sel)return;
 panels.forEach((ks,j)=>{
 let y=j*120,vals=rows.flatMap(r=>(j?ks:[2,3,5]).map(k=>r[k])).filter(Number.isFinite);
 ctx.fillStyle='#122034';ctx.fillRect(0,y,w,116);
 ks.forEach((k,l)=>{ctx.fillStyle=colors[l];ctx.fillText(labels[k]+' '+fmt(sel[k]),8+l*w/ks.length,y+17,w/ks.length-12)});
 if(!vals.length)return;
 let a=Math.min(...vals),b=Math.max(...vals),Y=v=>y+106-75*(v-a)/(b-a||1);
 ctx.fillStyle='#9db4ce';ctx.fillText(fmt(b),w-124,y+37);ctx.fillText(fmt(a),w-124,y+106);
 rows.forEach(r=>{
 let x=X(r);
 for(let l=0;l<ks.length;l++){
 let k=ks[l];if(r[k]==null)continue;
 if(k===4){
 ctx.fillStyle=r[4]>=r[1]?colors[0]:'#ff778d';ctx.fillRect(x,Y(r[2]),1,Math.max(1,Y(r[3])-Y(r[2])));
 ctx.fillRect(x-1.5,Math.min(Y(r[1]),Y(r[4])),4,Math.max(1,Math.abs(Y(r[1])-Y(r[4]))))
 }else{ctx.fillStyle=colors[l];ctx.fillRect(x-1,Y(r[k])-1,3,3)}
 }
 })
 });
 ctx.fillStyle='#ffffff66';ctx.fillRect(X(sel),0,1,1080)
}
plot.onpointermove=e=>{if(rows.length)draw(rows.reduce((b,r,i)=>Math.abs(X(r)-e.offsetX)<Math.abs(X(rows[b])-e.offsetX)?i:b,0))};
sym.onchange=el('all').onclick=()=>reset();el('week').onclick=()=>reset(7);
lo.onchange=hi.onchange=window.onresize=range;reset(7);
</script></html>"""

