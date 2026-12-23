import pandas as pd
import numpy as np
from labeling.generate_labels import KEYS
from .config import CFG
from .leakage_audit import exact,keys

REG = "net_return gross_return net_r_multiple mfe_percent mae_percent holding_minutes".split()
CLASSES = {1:"TP_FIRST",-1:"SL_FIRST",0:"TIMEOUT"}

def supervised(y,t,m,s,d,c):
    keys(y,m,s,d,c.name)
    exact(t,y)
    if (y.decision_time>=CFG.lock).any() or (y.entry_time<y.decision_time+c.latency_ms).any() or (
            y.exit_time<y.entry_time).any() or not (y.signal_time+1==y.decision_time).all():
        raise ValueError("Timing violation")
    resolved = y.label.notna()
    if (resolved&(~y.label.isin(CLASSES)|y.entry_time.isna()|y.exit_time.isna())).any():
        raise ValueError("Invalid outcome")
    good = resolved & (y.exit_time<CFG.lock).fillna(False)
    r = y[KEYS+["candidate_id","entry_time","exit_time","exit_reason"]].copy()
    r = r.rename(columns={"exit_time":"label_end_time"})
    r["primary"] = y.label.map(CLASSES).where(good)
    r["eligible"] = good.astype(bool)
    r.loc[~good,"label_end_time"] = pd.NA
    for k in REG:
        r[k] = y[k].where(good&np.isfinite(y[k]))
        r[k+"_eligible"] = r[k].notna()
    return r

