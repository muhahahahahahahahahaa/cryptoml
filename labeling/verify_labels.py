"""Offline integrity checks for versioned label partitions."""
import numpy as np
import pandas as pd
from .generate_labels import DATA,KEYS,CONFIGS,digest,load,partition

def verify(r,d,c):
    valid = r.label.notna()
    entered = r.entry_time.notna()
    if (r.decision_time.duplicated().any() or not r.decision_time.is_monotonic_increasing
        or (r.signal_time+1!=r.decision_time).any()
        or (r.entry_time<r.decision_time+c.latency_ms).any()
        or (r.exit_time<r.entry_time).any() or (r.exit_time>=r.entry_time+c.bars*900000).any()
        or not valid.equals(r.exit_reason.isin(["tp","sl","gap_tp","gap_sl","timeout"]))
        or not valid.equals(r.gross_return.notna())
        or not (r.label[valid]==r.exit_reason[valid].map(dict(tp=1,gap_tp=1,sl=-1,gap_sl=-1,timeout=0))).all()
        or (entered&((d*(r.reference_entry_price-r.stop_loss)<=0)|
             (d*(r.tp1-r.reference_entry_price)<=0))).any()
        or (r.holding_minutes>c.bars*15).any() or (r.mfe_percent<0).any() or (r.mae_percent>0).any()):
        raise ValueError("Chronology or outcome invariant")
    np.testing.assert_allclose(r.net_return,r.gross_return-r.commission_cost-r.spread_cost-r.slippage_cost-r.funding_cost,
                               equal_nan=True,atol=1e-14)

def checkpoint(m,s,d):
    return DATA/"checkpoints"/"v1"/m/(s+"_"+str(d)+".json")

def reusable(j,sig):
    return j.get("signature")==sig and bool(j.get("outputs")) and all(
        (DATA/p).is_file() and digest(DATA/p)==v for p,v in j["outputs"].items())

def verify_all():
    from .resume_labels import jobs,signature
    from .generate_labels import inputs
    total = 0
    for m,s in jobs():
        _,hashes = inputs(m,s)
        for d in ([1] if m=="spot" else [1,-1]):
            j = load(checkpoint(m,s,d))
            if not reusable(j,signature(m,s,d,hashes)):
                raise ValueError("Stale partition "+s)
            for c in CONFIGS:
                r = pd.read_parquet(partition("outcomes",m,s,d,c.name))
                verify(r,d,c)
                y = pd.read_parquet(partition("baseline",m,s,d,c.name))
                pd.testing.assert_frame_equal(r[y.columns],y)
                total += len(y)
                if c.bars==16:
                    a = pd.read_parquet(partition(m,m,s,d,"candidates"))
                    b = pd.read_parquet(partition("strategies",m,s,d,c.name))
                    pd.testing.assert_frame_equal(a,b[a.columns])
                    ref = r.iloc[a.outcome_row].reset_index(drop=True)
                    for k in ["decision_time","label","exit_time","exit_reason"]:
                        pd.testing.assert_series_equal(ref[k],b[k])
                    if a.candidate_id.duplicated().any():
                        raise ValueError("Repeated strategy ID")
            print("Verified",m,s,d,flush=True)
    print("Baseline labels",total)

if __name__=="__main__":
    verify_all()
