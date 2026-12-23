"""Offline inputs and deterministic per-direction partitions."""
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from collectors.futures_features import (paths,sources,read,feature,audit,spot_volume,load,digest,ROOT)
from collectors.verify_futures_features import journal
from collectors.resume_volume import journal as spot_journal
from collectors.verify_volume import verified
from strategies.entry_candidates import allowed,candidates,ids
from strategies.config import CONFIGS
from risk.validation import barriers
from risk.trade_costs import costs,settlements
from .execution import entries,M
from .triple_barrier import scan,REASONS

DATA = ROOT.parent/"research_labels"
KEYS = "market symbol timeframe decision_time direction strategy_id barrier_config_id".split()
OHLC = ["open","high","low","close"]
RAW = ["open_time","close_time",*OHLC,"volume"]

def inputs(m,s):
    if m=="spot":
        minute = verified(s,"1m")
        feed = verified(s,"15m")
        p = spot_volume(s,"15m")[1]
        j = load(spot_journal(s,"15m"))
        if j["signature"]["inputs"]!=minute+feed or digest(p)!=j["hashes"][1]:
            raise ValueError("Spot lineage")
        return p,minute+feed+[j["hashes"][1]]
    files = paths(s)
    j = load(journal(s))
    manifest = ROOT/"manifests"/(s+"-processed.json")
    if j["signature"]["manifest"]!=digest(manifest) or j["signature"]["symbol"]!=s:
        raise ValueError("Stale Futures manifest")
    info = load(manifest)
    for kind in ("klines","funding","mark_price"):
        actual = {p.relative_to(ROOT).as_posix():digest(p) for p in sources(s,kind)}
        expected = {k:v["sha256"] for k,v in info.items() if k.startswith(f"processed/{kind}/{s}/")}
        if not actual or actual!=expected:
            raise ValueError("Unexpected Futures partitions")
    for k in ("research","research_enriched","eligible","alignment"):
        if digest(files[k])!=j["outputs"][k]:
            raise ValueError(k)
    return files["research_enriched"],[digest(journal(s))]

def dataset(m,s,path):
    if len(pq.read_schema(path))!=(266 if m=="spot" else 316):
        raise ValueError("Research schema")
    f = pd.read_parquet(path,columns=allowed(m))
    events = None
    if m=="spot":
        def quality(t,frame):
            q = pd.read_parquet(audit(s,t),columns=["open_time","close_time","valid","incomplete","segment"])
            if not frame[RAW[:2]].equals(q[RAW[:2]]):
                raise ValueError("Spot alignment")
            return q.segment.where(q.valid&~q.incomplete,-1)
        valid = quality("15m",f)>0
        x = pd.read_parquet(feature(s,"1m"),columns=RAW)
        x["segment"] = quality("1m",x)
        x = x[x.segment>0]
    else:
        a = pd.read_parquet(paths(s)["eligible"])
        if not np.array_equal(a.decision_ms,f.close_time+1):
            raise ValueError("Decision mismatch")
        valid = a.technical
        x = read(s,"klines",RAW+["segment"])
        ev = read(s,"funding",["event_time","funding_rate","funding_interval_hours"])
        mark = read(s,"mark_price",["event_time","close"])
        t = ev.event_time.to_numpy()
        if np.any(np.diff(t)<=0):
            raise ValueError("Settlement order")
        mark_price = mark.set_index("event_time").close.reindex(t//M*M-1).to_numpy()
        h = ev.funding_interval_hours.to_numpy()[1:]
        dt = np.diff(t)
        gaps = np.r_[False,np.where(np.isfinite(h),abs(dt-h*3600000)>M,dt>43200000)]
        events = t,mark_price*ev.funding_rate.to_numpy(),gaps
    f = f.loc[valid].reset_index(drop=True).astype(float)
    for frame,step in ((x,M),(f,15*M)):
        if ((frame.open_time%step!=0)|(frame.close_time!=frame.open_time+step-1)).any() or (
                frame.open_time.diff().dropna()<=0).any():
            raise ValueError("Invalid clock")
    # A zero-trade candle does not provide an executable fill.
    seg = x.segment.to_numpy().copy()
    seg[x.volume.to_numpy()<=0] = -1
    return f,(x.open_time.to_numpy(),np.ascontiguousarray(x[OHLC].to_numpy(float)),seg),events

def header(f,m,s,d,strategy):
    r = pd.DataFrame(dict(signal_time=f.close_time.astype("int64")))
    r["decision_time"] = r.signal_time+1
    r["market"],r["symbol"],r["timeframe"] = m,s,"15m"
    r["direction"],r["strategy_id"] = ("long" if d==1 else "short"),strategy
    r["candidate_id"] = ids(m,s,d,strategy,r.decision_time)
    return r

def simulate(f,minute,events,m,s,d,c):
    if m=="spot" and d<0:
        raise ValueError("Spot short")
    r = header(f,m,s,d,"baseline")
    r["barrier_config_id"],r["bars"] = c.name,c.bars
    times,ohlc,segment = minute
    decision = r.decision_time.to_numpy()
    at,j,present = entries(decision,times,c.latency_ms)
    prev = np.searchsorted(times,decision-M)
    present &= (j-prev==(at-decision)//M+1)&(segment[j]>0)
    present &= segment[j]==segment[np.minimum(prev,len(times)-1)]
    e = np.where(present,ohlc[j,0],np.nan)
    sl,tp,ok = barriers(f,e,d,c)
    result = scan(times,ohlc,segment,j,present,ok,sl,tp,d,c.bars*15)
    code,end,price,best,worst,duration,t1,t2,t3,ts = result.T
    funds = settlements(at,end,events,d,e,(code==2)|(code==3))
    r["scheduled_entry_time"] = at
    r["entry_time"] = pd.array(np.where(present&ok,at,np.nan),dtype="Int64")
    r["reference_entry_price"] = e
    r["simulated_entry_price"] = np.where(ok,e*(1+d*(c.spread/2+c.slippage)),np.nan)
    r["stop_loss"] = sl
    r[["tp1","tp2","tp3"]] = tp
    r["exit_time"] = pd.array(end,dtype="Int64")
    r["exit_price"] = price
    r["exit_reason"] = REASONS[code.astype(int)]
    r["label"] = pd.array(np.array([np.nan,np.nan,1,-1,0,np.nan,1,-1])[code.astype(int)],dtype="Int8")
    r["holding_minutes"] = duration
    r[["time_to_tp1","time_to_tp2","time_to_tp3","time_to_sl"]] = result[:,6:]
    for key,val in (("mfe",best),("mae",worst)):
        r[key+"_percent"] = val*100/e
        r[key+"_r"] = val/np.where(ok,abs(e-sl),np.nan)
    return r.assign(**costs(e,price,d,sl,funds,c))

def strategy_rows(f,out,m,s,d):
    for name,idx,why in candidates(f,m,d):
        if len(idx):
            h = header(f.iloc[idx],m,s,d,name)
            h["reason"] = why
            h["barrier_config_id"] = out.barrier_config_id.iloc[0]
            h["outcome_row"] = idx
            yield h

def partition(kind,m,s,d,name):
    return DATA/kind/"v1"/m/s/("long" if d==1 else "short")/(name+".parquet")
