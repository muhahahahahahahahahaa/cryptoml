"""One verified symbol per transaction. Shared immutable feature and label references."""
import argparse
import time
import shutil
import numpy as np
import pandas as pd
from collectors.sr_features import peak_mb
from labeling.resume_labels import jobs
from .config import DATA,CFG,ms,PRIMARY,VARIANTS
from .dataset_builder import lineage,sources,targets,load,CONFIGS
from .walk_forward import calendar,split
from .sample_weights import uniqueness
from .feature_registry import NAMES
from .dataset_audit import coverage
from .resume_datasets import signature,reusable,Stage

def variants(m,d):
    return [v for v in VARIANTS if v.startswith(m) and v.endswith("long" if d==1 else "short")]

def journal(m,s):
    return DATA/"checkpoints"/"v1"/m/(s+".json")

def folds(stage,m,s,d,x,r,match):
    side = "long" if d==1 else "short"
    key = f"v1/{m}/{s}/{side}"
    times = r.decision_time.to_numpy()
    ends = r.label_end_time.to_numpy(float,na_value=np.nan)
    starts = r.entry_time.to_numpy(float,na_value=np.nan)
    summary,samples = [],[]
    for fold in calendar(m):
        name,left,right,end = fold
        train,val,purge,censor = split(times,ends,fold)
        i,j = np.flatnonzero(train),np.flatnonzero(val)
        if not len(i):
            continue
        n,u = uniqueness(starts[i].astype("int64"),ends[i].astype("int64"))
        if np.any(ends[i]>=right) or np.any(ends[j]>=end):
            raise ValueError("Overlapping labels")
        stage.save(f"weights/{key}/{name}.parquet",pd.DataFrame(dict(row=i,concurrent=n,uniqueness=u)))
        index = np.flatnonzero(train|val|purge|censor)
        role = np.select([train,val,purge],[1,2,3],default=4)
        stage.save(f"folds/{key}/{name}.parquet",pd.DataFrame(dict(row=index,role=role[index].astype("int8"))))
        sampled = i[np.linspace(0,len(i)-1,min(len(i),CFG.sample_per_symbol),dtype=int)]
        samples.append(x.iloc[sampled].assign(_row=sampled,_fold=name))
        for label,which in (("train",i),("validation",j)):
            y = r.primary.iloc[which].value_counts()
            summary.append(dict(fold=name,train_start=left,validation_start=right,validation_end=end,
                role=label,count=len(which),tp=int(y.get("TP_FIRST",0)),sl=int(y.get("SL_FIRST",0)),
                timeout=int(y.get("TIMEOUT",0)),purged=int(purge.sum()),censored=int(censor.sum()),
                excluded=int(((times>=left)&(times<end)&~np.isfinite(ends)).sum()),
                comparable=int(match[which].sum()),uniqueness=float(u.mean()) if label=="train" else None,
                concurrency=float(n.mean()) if label=="train" else None,
                earliest=int(times[which[0]]) if len(which) else None,latest=int(times[which[-1]]) if len(which) else None,
                overlap_violations=0))
    stage.save(f"manifests/{key}/summary.parquet",pd.DataFrame(summary))
    stage.save(f"manifests/{key}/sample.parquet",pd.concat(samples,ignore_index=True))

def prepare(m,s):
    start = time.perf_counter()
    js = journal(m,s)
    sig = signature(lineage(m,s))
    if js.exists() and reusable(load(js),sig):
        print("Verified checkpoint",m,s,flush=True)
        return
    stage = Stage()
    key = f"v1/{m}/{s}"
    x,t,segments,match,invalid = sources(m,s)
    n = len(x)
    stage.save(f"registry/{key}/features.parquet",x)
    stage.save(f"masks/{key}/timestamps.parquet",pd.DataFrame(dict(decision_time=t,period=np.where(
        t<CFG.lock,"development",np.where(t<ms(CFG.final_end),"locked","reserved")))))
    stage.save(f"masks/{key}/comparison.parquet",pd.DataFrame(dict(decision_time=t[:n],comparable=match,segment=segments)))
    stage.save(f"manifests/{key}/coverage.parquet",coverage(x,t[:n],segments))
    counts = {}
    for d in ([1] if m=="spot" else [1,-1]):
        side = "long" if d==1 else "short"
        for c in CONFIGS:
            r,refs = targets(m,s,d,c,t)
            stage.save(f"targets/{key}/{side}/{c.name}.parquet",r)
            if c.name!=PRIMARY: continue
            stage.save(f"targets/{key}/{side}/strategy_refs.parquet",refs)
            folds(stage,m,s,d,x,r,match)
            counts[side] = dict(rows=len(r),eligible=int(r.eligible.sum()),strategies=len(refs),
                comparable=int((r.eligible.to_numpy(bool)&match[:len(r)]).sum()),
                net_eligible=int(r.net_return_eligible.sum()),guard=n-len(r))
            for v in variants(m,d):
                cols = [k for k in x if "enriched" in v or k in NAMES[:266]]
                stage.save(f"{v}/v1/{s}.json",dict(market=m,symbol=s,variant=v,direction=side,
                        features=f"registry/{key}/features.parquet",columns=cols,barrier_config_id=PRIMARY,
                        targets=f"targets/{key}/{side}/{PRIMARY}.parquet",folds=f"folds/{key}/{side}",
                        masks=f"masks/{key}",weights=f"weights/{key}/{side}"))
    metrics = dict(development=n,invalid_source=invalid,holdout=int(((t>=CFG.lock)&(t<ms(CFG.final_end))).sum()),
                   reserved=int((t>=ms(CFG.final_end)).sum()),seconds=time.perf_counter()-start,
                   peak_mib=peak_mb(),size=sum(p.stat().st_size for p,_,_ in stage.pairs),
                   counts=counts,duplicate_keys=0,unmatched=0,future_violations=0)
    if signature(sig["source"])!=sig: raise RuntimeError("Code changed")
    stage.publish(js,sig,metrics)
    print(m,s,metrics,flush=True)

def run(pilot=None):
    DATA.mkdir(parents=True,exist_ok=True)
    free = shutil.disk_usage(DATA).free
    print("Free GiB",free/2**30,flush=True)
    if free<(4 if pilot else 10)*2**30: raise OSError("Staging space")
    for m,s in jobs():
        if not pilot or s==pilot:
            print("Checking",m,s,flush=True)
            prepare(m,s)

if __name__=="__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--pilot",choices=sorted({s for _,s in jobs()}))
    run(p.parse_args().pilot)
