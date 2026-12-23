import numpy as np
from collectors.verify_futures_features import clocks
from collectors.futures_features import CFG as FUTURES

def audit_clock(a,t,s,m):
    if (not np.array_equal(a.decision_ms,t) or not a.symbol.eq(s).all()
        or not a.market.eq("usdm" if m=="futures" else "spot").all()
        or not a.venue.eq("binance").all() or (a.base_end_ms!=t).any()):
        raise ValueError("Source clock or identity")
    for tf in ("30m","1h","4h"):
        end = a["tf"+tf+"_end_ms"]
        avail = a["tf"+tf+"_available_ms"]
        if (end.isna()!=avail.isna()).any() or (avail>t).any() or (end>avail).any():
            raise ValueError("Future feature")
    if m=="futures":
        clocks(a,FUTURES)

def keys(y,m,s,d,config,strategy=False):
    if m not in ("spot","futures") or d not in (1,-1) or (m=="spot" and d<0):
        raise ValueError("Market or direction")
    for k,val in dict(market=m,symbol=s,direction="long" if d==1 else "short",timeframe="15m",
                      barrier_config_id=config).items():
        if not y[k].eq(val).fillna(False).all():
            raise ValueError("Key mismatch "+k)
    if y[["decision_time","strategy_id"]].isna().any().any() or y.duplicated(["decision_time","strategy_id"]).any():
        raise ValueError("Invalid or duplicate key")
    if strategy:
        if y.strategy_id.eq("baseline").any(): raise ValueError("Mixed label family")
    elif not y.strategy_id.eq("baseline").all():
        raise ValueError("Mixed label family")

def exact(t,y):
    if np.any(np.diff(t)<=0) or not np.array_equal(t,y.decision_time):
        raise ValueError("Duplicate or unmatched decision key")

