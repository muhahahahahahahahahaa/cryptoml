"""Source partition validation, materialized predictors, and separate targets."""
import pandas as pd
import numpy as np
import pyarrow.parquet as pq
from collectors.rebuild_features_v2 import downstream
from labeling.generate_labels import (paths,spot_volume,spot_journal,load,digest,journal,audit,
                                      KEYS,partition,CONFIGS,DATA as LABELS)
from labeling.verify_labels import checkpoint
from .config import CFG,PRIMARY,ms
from .feature_registry import NAMES,SCHEMA,ALLOW,transform
from .leakage_audit import audit_clock,keys,exact
from .targets import supervised,REG

def checked(p,expected):
    h = digest(p)
    if h!=expected:
        raise ValueError("Fingerprint mismatch "+str(p))
    return h

def lineage(m,s):
    result = {}
    if m=="spot":
        j = load(spot_journal(s,"15m"))
        base = spot_volume(s,"15m")[1]
        v2 = base.parents[3]
        a = downstream(s)[2]
        mtf = load(v2/"checkpoints"/(s+"_mtf.json"))
        inputs = j["signature"]["inputs"]
        if inputs[-1]!=mtf["hashes"][1]: raise ValueError("Stale MTF")
        checked(a,mtf["hashes"][2])
        checked(audit(s,"15m"),inputs[3])
        expected = inputs+[checked(base,j["hashes"][1])]
    else:
        j = load(journal(s))
        for k in ("research","research_enriched","alignment","eligible"):
            checked(paths(s)[k],j["outputs"][k])
        expected = [digest(journal(s))]
    result["source"] = expected
    for d in ([1] if m=="spot" else [1,-1]):
        js = checkpoint(m,s,d)
        label = load(js)
        if label["signature"]["inputs"]!=expected:
            raise ValueError("Labels use other features")
        for c in CONFIGS:
            for k in (["outcomes","baseline","strategies"] if c.name==PRIMARY else ["outcomes","baseline"]):
                p = partition(k,m,s,d,c.name)
                checked(p,label["outputs"][p.relative_to(LABELS).as_posix()])
        result[str(d)] = digest(js)
    return result

def sources(m,s):
    spot = m=="spot"
    path = spot_volume(s,"15m")[1] if spot else paths(s)["research_enriched"]
    schema = pq.read_schema(path)
    if [(k.name,str(k.type)) for k in schema]!=list(SCHEMA.items())[:266 if spot else 316]:
        raise ValueError("Schema migration required")
    if not spot and pq.read_schema(paths(s)["research"]).names!=NAMES[:266]:
        raise ValueError("Technical schema")
    if spot:
        q = pd.read_parquet(audit(s,"15m"),columns=["valid","incomplete","segment","close_time"])
        keep = (q.valid&~q.incomplete).to_numpy()
        segment = q.segment.to_numpy()[keep]
        comparable = np.ones(len(segment),bool)
        a = pd.read_parquet(downstream(s)[2]).loc[keep].reset_index(drop=True)
    else:
        q = pd.read_parquet(paths(s)["eligible"])
        keep = q.technical.to_numpy()
        comparable = q.full_cross_market.to_numpy()[keep]
        a = pd.read_parquet(paths(s)["alignment"]).loc[keep].reset_index(drop=True)
        segment = a.segment.to_numpy()
    times = pd.read_parquet(path,columns=["close_time"]).close_time.to_numpy()+1
    if not np.array_equal(times,q.close_time+1 if spot else q.decision_ms):
        raise ValueError("Quality keys")
    t = times[keep]
    if np.any(np.diff(t)<=0) or np.any(t%900000):
        raise ValueError("Invalid clock")
    audit_clock(a,t,s,m)
    mtf_valid = a.base_valid.to_numpy()
    del a
    n = int(np.searchsorted(t,CFG.lock))
    frames = []
    for i in range(0,len(schema),48):
        cols = [k for k in schema.names[i:i+48] if k in ALLOW]
        if not cols: continue
        src = paths(s)["research"] if not spot and i+48<=266 else path
        x = pd.read_parquet(src,columns=list(dict.fromkeys(["close",*cols])))
        frames.append(transform(x.loc[keep].iloc[:n].reset_index(drop=True)))
    result = pd.concat(frames,axis=1)
    result.loc[~mtf_valid[:n],[k for k in result if k.startswith(("tf","mtf_"))]] = np.nan
    return result,t,segment[:n],comparable[:n],int((~keep).sum())

def targets(m,s,d,c,t):
    # Conservative right censoring keeps every potential outcome out of the lock.
    limit = CFG.lock-c.bars*900000-60000
    path = partition("outcomes",m,s,d,c.name)
    filters = [("decision_time","<",limit)]
    cols = KEYS+["candidate_id","entry_time","exit_time","exit_reason","label","signal_time",*REG]
    y = pd.read_parquet(path,columns=cols,filters=filters)
    b = pd.read_parquet(partition("baseline",m,s,d,c.name),filters=filters)
    pd.testing.assert_frame_equal(y[b.columns],b)
    out = supervised(y,t[t<limit],m,s,d,c)
    if c.name==PRIMARY:
        strategy = pd.read_parquet(partition("strategies",m,s,d,c.name),filters=filters)
        keys(strategy,m,s,d,c.name,True)
        ix = out.decision_time.searchsorted(strategy.decision_time)
        if not np.array_equal(ix,strategy.outcome_row):
            raise ValueError("Incorrect strategy reference")
        for k in ["decision_time","label","exit_time","exit_reason"]:
            pd.testing.assert_series_equal(y[k].iloc[ix].reset_index(drop=True),strategy[k])
        refs = strategy[KEYS+["candidate_id","outcome_row"]].copy()
        refs["eligible"] = out.eligible.to_numpy()[ix]
        return out,refs
    return out,None

