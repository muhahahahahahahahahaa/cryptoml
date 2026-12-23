"""Pooled fold fits from bounded training-only samples. No holdout labels."""
import json
import time
import numpy as np
import pandas as pd
from collectors.resume_futures_features import pending,commit
from collectors.sr_features import peak_mb
from .config import CFG,DATA,REPORT,VARIANTS
from .dataset_builder import load,digest
from .prepare_datasets import jobs,journal
from .feature_registry import check,registry
from .feature_selection import select
from .walk_forward import calendar

FILES = "dataset_summary feature_registry feature_coverage feature_redundancy feature_selection fold_summary purge_audit class_distribution sample_uniqueness leakage_audit".split()

def collect(only=None):
    summary,coverage,folds,stats,edges,heat = [],[],[],[],[],{}
    for v in VARIANTS:
        market,side = v.split("_")[0],v.split("_")[-1]
        samples = []
        for m,s in jobs():
            if m!=market or (only and s not in only): continue
            info = load(journal(m,s))["metrics"].copy()
            counts = info.pop("counts")[side]
            ref = load(DATA/v/"v1"/(s+".json"))
            cols = ref["columns"]
            check(cols)
            key = f"v1/{m}/{s}"
            tags = dict(variant=v,market=m,direction=side,symbol=s)
            summary.append(dict(**tags,**info,**counts,features=len(cols)))
            cov = pd.read_parquet(DATA/f"manifests/{key}/coverage.parquet")
            coverage.append(cov[cov.feature.isin(cols)].assign(**tags))
            folder = DATA/"manifests"/key/side
            frame = pd.read_parquet(folder/"summary.parquet").assign(**tags,holdout=info["holdout"])
            sample = pd.read_parquet(folder/"sample.parquet",columns=cols+["_fold"])
            missing = sample[cols].isna().mean(axis=1).groupby(sample["_fold"]).mean()*100
            frame["sample_missing_percent"] = frame.fold.map(missing)
            folds.append(frame)
            samples.append(sample)
        if not samples: continue
        pool = pd.concat(samples,ignore_index=True)
        for name in sorted(pool._fold.unique()):
            start = time.perf_counter()
            x = pool.loc[pool._fold==name,cols]
            state,links,matrix = select(x)
            elapsed = time.perf_counter()-start
            stats.append(state.assign(variant=v,fold=name,fit_rows=len(x),fit_seconds=elapsed))
            edges.extend((v,name,*r) for r in links)
            heat[v+name] = [matrix.columns.tolist(),json.loads(matrix.round(3).to_json(orient="values"))]
        print("Fitted",v,len(samples),peak_mb(),flush=True)
    f = pd.concat(folds,ignore_index=True)
    selected = pd.concat(stats,ignore_index=True)
    summary = pd.DataFrame(summary)
    totals = selected.groupby(["variant","fold"]).agg(before=("selected","size"),after=("selected","sum"),
             fit_rows=("fit_rows","first"),fit_seconds=("fit_seconds","first")).reset_index()
    f = f.merge(totals,on=["variant","fold"],validate="many_to_one")
    keys = ["variant","symbol","fold"]
    tr = f[f.role=="train"]
    leak = tr[keys+["overlap_violations"]].merge(summary[["variant","symbol","duplicate_keys","future_violations","unmatched","peak_mib","seconds"]],
                   on=["variant","symbol"],validate="many_to_one")
    return [summary,registry(),pd.concat(coverage,ignore_index=True),
            pd.DataFrame(edges,columns=["variant","fold","representative","feature","reason","pearson","spearman"]),
            selected,f,tr[keys+["purged","censored","excluded","validation_start","validation_end"]],
            f[keys+["role","count","tp","sl","timeout"]],tr[keys+["count","uniqueness","concurrency"]],leak],heat

def paths():
    return [REPORT/("ml_"+k+".csv") for k in FILES]+[REPORT/"ml_dataset_dashboard.html",
              DATA/"registry/v1/selection.parquet",DATA/"registry/v1/registry.parquet",DATA/"manifests/v1/experiment.json"]

def generate():
    tables,heat = collect()
    pairs = pending(paths())
    for pair,table in zip(pairs,tables):
        table.to_csv(pair[0],index=False)
        if len(pd.read_csv(pair[0]))!=len(table): raise ValueError("Truncated report")
    for pair,table in zip(pairs[-3:-1],[tables[4],tables[1]]):
        table.to_parquet(pair[0],compression="zstd",index=False)
    def records(f):
        return json.loads(f.to_json(orient="records"))
    payload = dict(summary=records(tables[0]),folds=records(tables[5]),edges=records(tables[3]),
                   heat=heat,missing=records(tables[4].groupby(["variant","fold"]).missing.apply(
                   lambda x: np.histogram(x,[0,.01,.1,.5,.8,1.01])[0].tolist()).reset_index()))
    pairs[-4][0].write_text(HTML.replace("__DATA__",json.dumps(payload,allow_nan=False)),encoding="utf8")
    experiment = dict(lock=CFG.lock,end=CFG.final_end,calendar={m:list(calendar(m)) for m in ("spot","futures")},
                      checkpoints={str(p):digest(p) for p in [journal(m,s) for m,s in jobs()]},
                      files={str(p):digest(tmp) for tmp,p,_ in pairs[:-1]})
    pairs[-1][0].write_text(json.dumps(experiment,sort_keys=True))
    commit(pairs)

def verify_reports():
    manifest = load(paths()[-1])
    for p,h in {**manifest["files"],**manifest["checkpoints"]}.items():
        from pathlib import Path
        if digest(Path(p))!=h: raise ValueError("Stale experiment")
    f = pd.read_csv(paths()[5])
    if (f.validation_end>CFG.lock).any() or not (f.tp+f.sl+f.timeout==f["count"]).all():
        raise ValueError("Invalid reports")
    state = pd.read_parquet(paths()[-3])
    for (v,name),group in state.groupby(["variant","fold"]):
        check(group.feature)
        r = f[(f.variant==v)&(f.fold==name)]
        if r.empty or not (r.after==group.selected.sum()).all():
            raise ValueError("Fit count mismatch")
    print("Reports verified",len(f),"fold roles",flush=True)


HTML = """<!doctype html><meta charset="utf-8"><title>CryptoML · Dataset audit</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
body{background:#0b1422;color:#ecf4ff;font:15px system-ui;margin:3% auto;padding:0 18px;max-width:1180px}
select{font:inherit;color:white;background:#18304a;border:1px solid #34516e;padding:9px;margin:3px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(440px,100%),1fr));gap:15px}
article{background:#122437;padding:18px;border-radius:12px}p,small{color:#bed0e1;line-height:1.55}
b{color:#57e5c1}canvas{width:100%}#timeline{position:relative;height:17px;background:#34435b}
i{display:block;height:100%;position:absolute;background:#31c6a8}i+i{background:#e8be69}
#groups{overflow:auto;max-height:250px}h2{font-size:17px}label{display:inline-block}
</style>
<h1>CryptoML · Walk-forward audit</h1>
<p>15m baseline · 16 bars · UTC · validation windows exclude their right edge. Final outcomes locked from 2025-12-01.</p>
<label>Variant <select id="variant"></select></label><label>Symbol <select id="symbol"></select></label>
<label>Fold <select id="fold"></select></label><p id="cover"></p>
<main><article><h2>Expanding history</h2><div id="timeline"></div><p id="dates"></p><div id="counts"></div></article>
<article><h2>Training classes &amp; overlap</h2><div id="classes"></div><p id="unique"></p></article>
<article><h2>Training correlations · Pearson</h2><small>Pooled across instruments · first 16 candidates · teal positive, coral negative. Hover a cell for details.</small>
<canvas width="500" height="392" id="heat"></canvas><p id="cell"></p></article>
<article><h2>Fold selection · pooled training sample</h2><div id="selection"></div>
<h2>Features by missing fraction</h2><div id="missing"></div><h2>Redundancy groups</h2><div id="groups"></div></article></main>
<script>
const D=__DATA__,e=k=>document.getElementById(k),v=e('variant'),s=e('symbol'),f=e('fold'),
date=t=>new Date(t).toISOString().slice(0,10),fmt=n=>n.toLocaleString(),cv=e('heat'),ctx=cv.getContext('2d');
function options(el,values){let old=el.value;el.innerHTML='';for(let value of new Set(values))el.add(new Option(value,value));if(values.includes(old))el.value=old}
function syms(){options(s,D.summary.filter(a=>a.variant===v.value).map(a=>a.symbol));folds()}
function folds(){options(f,D.folds.filter(a=>a.variant===v.value&&a.symbol===s.value).map(a=>a.fold));draw()}
function draw(){
 const match=a=>a.variant===v.value&&a.fold===f.value,rows=D.folds.filter(a=>match(a)&&a.symbol===s.value),
 a=rows.find(r=>r.role==='train'),b=rows.find(r=>r.role==='validation'),q=D.summary.find(r=>r.variant===v.value&&r.symbol===s.value);
 e('cover').textContent='Development '+fmt(q.development)+' · Supervised '+fmt(q.eligible)+' · Comparable '+fmt(q.comparable)+' · Holdout rows only '+fmt(q.holdout);
 let ratio=100*(a.validation_start-a.train_start)/(a.validation_end-a.train_start);
 e('timeline').innerHTML='<i style="width:'+ratio+'%"></i><i style="left:'+ratio+'%;right:0"></i>';
 e('dates').textContent='Train '+date(a.train_start)+' → '+date(a.validation_start)+' · Validate → '+date(a.validation_end);
 e('counts').textContent='Train '+fmt(a.count)+' · Validation '+fmt(b.count)+' · Purged '+fmt(a.purged)+' · Validation censored '+fmt(a.censored)+' · Excluded '+fmt(a.excluded);
 e('classes').textContent='TP '+fmt(a.tp)+' · SL '+fmt(a.sl)+' · Timeout '+fmt(a.timeout);
 e('unique').textContent='Mean uniqueness '+a.uniqueness.toFixed(4)+' · Concurrent at entry '+a.concurrency.toFixed(2)+' · Sample missing '+a.sample_missing_percent.toFixed(2)+'%';
 e('selection').textContent=a.before+' → '+a.after+' predictors · '+fmt(a.fit_rows)+' rows';
 e('missing').textContent=D.missing.find(match).missing.map((n,i)=>['<1%','1–10%','10–50%','50–80%','≥80%'][i]+'  '+n).join(' · ');
 e('groups').innerHTML=D.edges.filter(match).map(x=>x.feature+' → <b>'+x.representative+'</b> ('+x.reason+')').join('<br>')||'No groups';
 let [names,A]=D.heat[v.value+f.value],z=21;ctx.clearRect(0,0,500,392);ctx.font='11px monospace';
 names.forEach((n,i)=>{ctx.fillStyle='#e8eef5';ctx.fillText(n,0,20+i*z,148);
 A[i].forEach((r,j)=>{ctx.fillStyle=r==null?'#25364a':'rgba('+(r<0?'250,117,110':'62,220,185')+','+(.06+.94*Math.abs(r))+')';ctx.fillRect(155+j*z,6+i*z,z-1,z-1)})});
 e('cell').textContent='';cv.onpointermove=event=>{let i=Math.floor((event.offsetY*392/cv.clientHeight-6)/z),j=Math.floor((event.offsetX*500/cv.clientWidth-155)/z);
 if(names[i]&&names[j])e('cell').textContent=names[i]+' × '+names[j]+' = '+(A[i][j]??'NA')}
}
options(v,D.summary.map(a=>a.variant));v.onchange=syms;s.onchange=folds;f.onchange=draw;syms();
</script>"""

if __name__=="__main__":
    generate()

