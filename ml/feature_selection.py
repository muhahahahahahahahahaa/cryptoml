"""Selection consumes a bounded training sample and no outcome."""
import numpy as np
import pandas as pd
from .config import CFG
from .feature_registry import check,EVENT
from .preprocessing import fit

def select(x,c=CFG):
    check(x.columns)
    stats = fit(x)
    stats["missing"] = x.isna().mean()
    stats["event"] = stats.index.isin(EVENT)
    stats["variance"] = x.var(ddof=0)
    stats["reason"] = "keep"
    stats["group"] = ""
    active = []
    edges = []
    for k in x:
        row = stats.loc[k]
        reason = None
        if row.missing==1: reason = "unseen"
        elif k in EVENT: continue
        elif row.missing>c.high_missing_threshold: reason = "missing"
        elif row.variance==0: reason = "constant"
        elif row.variance<c.near_zero: reason = "near_constant"
        if reason: stats.loc[k,"reason"] = reason
        else: active.append(k)
    for k,base in [("sell_pressure","buy_pressure"),("long_short_imbalance","global_long_short_ratio")]:
        if k in active and base in active:
            active.remove(k)
            stats.loc[k,["reason","group"]] = ["algebraic",base]
            edges.append((base,k,"algebraic",None,None))
    active.sort(key=lambda k:stats.at[k,"missing"])
    n = max(3,min(40,len(x)//5))
    p = x[active].corr(min_periods=n)
    s = x[active].corr(method="spearman",min_periods=n)
    kept = []
    for i,k in enumerate(active):
        for j in kept:
            other = active[j]
            u,v = p.iat[i,j],s.iat[i,j]
            if abs(u)>=c.correlation_threshold or abs(v)>=c.correlation_threshold:
                why = "duplicate" if x[k].equals(x[other]) else "correlated"
                stats.loc[k,["reason","group"]] = [why,other]
                edges.append((other,k,why,u,v))
                break
        else:
            kept.append(i)
    stats["selected"] = stats.reason=="keep"
    stats.index.name = "feature"
    return stats.reset_index(),edges,p.iloc[:16,:16]

def exploratory(train,labels):
    """Optional quantile-bin MI in nats, univariate association and median drift."""
    check(train.columns)
    result = []
    for k,x in train.items():
        bins = pd.qcut(x,10,duplicates="drop")
        table = pd.crosstab(bins,labels).to_numpy(float)
        mi = np.nan
        if table.sum():
            p = table/table.sum()
            q = np.outer(p.sum(1),p.sum(0))
            mi = (p[p>0]*np.log(p[p>0]/q[p>0])).sum()
        mid = len(x)//2
        result.append((k,mi,x.corr(labels,method="pearson"),x.iloc[mid:].median()-x.iloc[:mid].median()))
    return pd.DataFrame(result,columns=["feature","mi","association","median_drift"])
