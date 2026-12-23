"""Rebuild expected indexes from event clocks without reading locked outcomes."""
import argparse
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from .prepare_datasets import jobs,variants,journal
from .dataset_builder import lineage,load,CONFIGS,KEYS
from .resume_datasets import reusable,signature
from .config import CFG,DATA,PRIMARY,ms
from .feature_registry import check,NAMES
from .walk_forward import calendar,split
from .sample_weights import uniqueness
from .targets import REG

def require(ok,key):
    if not ok:
        raise ValueError(key)

def verify_one(m,s):
    j = load(journal(m,s))
    require(reusable(j,signature(lineage(m,s))),"Fingerprint")
    key = f"v1/{m}/{s}"
    time = pd.read_parquet(DATA/f"masks/{key}/timestamps.parquet")
    t = time.decision_time.to_numpy()
    require(np.all(np.diff(t)>0) and np.array_equal(time.period,np.where(t<CFG.lock,"development",
             np.where(t<ms(CFG.final_end),"locked","reserved"))),"Time partitions")
    t = t[t<CFG.lock]
    path = DATA/f"registry/{key}/features.parquet"
    schema = pq.read_schema(path)
    check(schema.names)
    require(pq.read_metadata(path).num_rows==len(t),"Feature count")
    match = pd.read_parquet(DATA/f"masks/{key}/comparison.parquet")
    require(np.array_equal(match.decision_time,t),"Mask")
    for d in ([1] if m=="spot" else [1,-1]):
        side = "long" if d==1 else "short"
        stem = key+"/"+side
        for v in variants(m,d):
            ref = load(DATA/v/"v1"/(s+".json"))
            require(ref["columns"]==[k for k in schema.names if "enriched" in v or k in NAMES[:266]]
                    and ref["features"]==path.relative_to(DATA).as_posix()
                    and ref["targets"]==f"targets/{stem}/{PRIMARY}.parquet","Variant")
        for c in CONFIGS:
            r = pd.read_parquet(DATA/f"targets/{stem}/{c.name}.parquet")
            require(np.array_equal(r.decision_time,t[t<CFG.lock-c.bars*900000-60000])
                and not r.duplicated(KEYS).any() and r.direction.eq(side).all()
                and r.symbol.eq(s).all() and r.market.eq(m).all() and r.barrier_config_id.eq(c.name).all()
                and not (r.entry_time<r.decision_time).any() and not (r.label_end_time>=CFG.lock).any()
                and r.eligible.eq(r.primary.notna()).all(),"Target key or lock")
            for k in REG:
                require(r[k+"_eligible"].eq(r[k].notna()).all(),"Regression mask")
            if c.name!=PRIMARY: continue
            refs = pd.read_parquet(DATA/f"targets/{stem}/strategy_refs.parquet")
            require(not refs.duplicated(KEYS).any() and np.array_equal(refs.decision_time,
                    r.decision_time.iloc[refs.outcome_row]),"Strategy references")
            a = pd.read_parquet(DATA/f"manifests/{stem}/sample.parquet",columns=["_row","_fold"])
            times = r.decision_time.to_numpy()
            ends = r.label_end_time.to_numpy(float,na_value=np.nan)
            starts = r.entry_time.to_numpy(float,na_value=np.nan)
            for fold in calendar(m):
                name,left,right,end = fold
                masks = split(times,ends,fold)
                i = np.flatnonzero(masks[0])
                if not len(i): continue
                index = pd.read_parquet(DATA/f"folds/{stem}/{name}.parquet")
                w = pd.read_parquet(DATA/f"weights/{stem}/{name}.parquet")
                for k,mask in enumerate(masks,1):
                    require(np.array_equal(index.row[index.role==k],np.flatnonzero(mask)),"Fold index")
                require(np.array_equal(w.row,i) and (ends[i]<right-CFG.safety_ms).all() and
                        (ends[masks[1]]<end).all() and np.isin(a._row[a._fold==name],i).all(),"Purging")
                n,u = uniqueness(starts[i].astype("int64"),ends[i].astype("int64"))
                require(np.array_equal(n,w.concurrent) and np.array_equal(u,w.uniqueness),"Weights")
    print("Verified",m,s,flush=True)

def run(pilot=None):
    for m,s in jobs():
        if not pilot or s==pilot:
            verify_one(m,s)
    if not pilot:
        from .reports import verify_reports
        verify_reports()

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot")
    run(parser.parse_args().pilot)
