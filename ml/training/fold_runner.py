"""Materialize one development fold in float32 after checking conversion."""
from .config import CFG,DATA,STATE,CLASSES,PRIMARY,require,calendar
from .experiment_registry import refs
from ml.walk_forward import split
from ml.feature_registry import check
from ml.feature_selection import select
import numpy as np
import pandas as pd
from pathlib import Path

KEYS="candidate_id symbol market direction decision_time entry_time label_end_time primary barrier_config_id strategy_id timeframe eligible".split()

def indices(ref,fold,matched=False):
    name=fold[0]
    y=pd.read_parquet(DATA/ref["targets"],columns=KEYS)
    t=y.decision_time.to_numpy()
    require(np.all(np.diff(t)>0) and (t<CFG.lock).all() and y.label_end_time.dropna().lt(CFG.lock).all(),"Decision lock")
    for k,value in dict(market=ref["market"],symbol=ref["symbol"],direction=ref["direction"],
            barrier_config_id=PRIMARY,strategy_id="baseline",timeframe="15m").items():
        require(y[k].eq(value).fillna(False).all(),"Mixed "+k)
    require(ref["market"]!="spot" or ref["direction"]=="long","Spot short")
    ends=y.label_end_time.to_numpy(float,na_value=np.nan)
    masks=split(t,ends,fold)
    path=DATA/ref["folds"]/(name+".parquet")
    if not path.exists():
        require(not masks[0].any(),"Missing fold")
        return None
    idx=pd.read_parquet(path)
    for i,m in enumerate(masks,1):
        require(np.array_equal(idx.row[idx.role==i],np.flatnonzero(m)),"Incorrect role")
    tr,va=np.flatnonzero(masks[0]),np.flatnonzero(masks[1])
    weights=pd.read_parquet(DATA/ref["weights"]/(name+".parquet"))
    require(np.array_equal(weights.row,tr),"Weight order")
    w=weights.uniqueness.to_numpy()
    if matched:
        a=pd.read_parquet(DATA/ref["masks"]/"comparison.parquet").iloc[:len(t)]
        require(np.array_equal(t,a.decision_time),"Comparison key")
        ok=a.comparable.to_numpy()
        w=w[ok[tr]]
        tr,va=tr[ok[tr]],va[ok[va]]
    both=y.iloc[np.r_[tr,va]]
    require(both.eligible.all() and both.primary.isin(CLASSES).all() and
            (both.entry_time>=both.decision_time).all() and (both.label_end_time>=both.entry_time).all()
            and (ends[tr]<fold[2]).all() and (ends[va]<fold[3]).all(),"Leakage")
    return tr,va,w,both.reset_index(drop=True)

def normalize(w):
    require(np.isfinite(w).all() and np.all(w>0),"Invalid weights")
    return w/w.mean()

def row_hash(frame):
    import hashlib
    return hashlib.sha256(pd.util.hash_pandas_object(frame,index=False).to_numpy().tobytes()).hexdigest()

def materialize(exp,v,fold,features=True):
    blocks=[]
    rows=[[],[]]
    cols=None
    for ref in refs(v):
        if exp=="pilot" and ref["symbol"]!="BTCUSDT": continue
        require(v.startswith(ref["market"]) and v.endswith(ref["direction"]),"Variant")
        x=indices(ref,fold,exp=="matched")
        if x is None: continue
        tr,va,w,both=x
        if not len(both): continue
        require(cols is None or cols==ref["columns"],"Column order")
        cols=ref["columns"]
        check(cols)
        rows[0].append(both.iloc[:len(tr)])
        rows[1].append(both.iloc[len(tr):])
        blocks.append((ref,tr,va,w))
    require(blocks,"Empty split")
    a,b=[pd.concat(g,ignore_index=True) for g in rows]
    require(len(a)>0 and len(b)>0 and set(a.primary)==set(CLASSES),"Insufficient matched data")
    meta=b.rename(columns={"candidate_id":"sample_id","primary":"actual_class"}).drop(columns=["entry_time","eligible","strategy_id","timeframe"])
    info=dict(train=len(a),validation=len(b),train_hash=row_hash(a),validation_hash=row_hash(b),
              max_train_end=int(a.label_end_time.max()),min_validation=int(b.decision_time.min()),
              max_validation_end=int(b.label_end_time.max()),validation_start=fold[2],validation_end=fold[3])
    if not features: return meta,info
    y=pd.Categorical(a.primary,categories=CLASSES).codes.astype(int)
    w=normalize(np.concatenate([z[3] for z in blocks])) if exp=="weighted" else None
    X=np.empty((len(a),len(cols)),np.float32)
    V=np.empty((len(b),len(cols)),np.float32)
    i=j=0
    for ref,tr,va,_ in blocks:
        for first in range(0,len(cols),40):
            keys=cols[first:first+40]
            raw=pd.read_parquet(DATA/ref["features"],columns=keys).to_numpy()
            for ix,mat,pos in ((tr,X,i),(va,V,j)):
                z=raw[ix]
                values=z.astype("float32")
                require(np.allclose(z,values,rtol=1e-6,atol=1e-12,equal_nan=True),"Float32 precision")
                mat[pos:pos+len(ix),first:first+len(keys)]=values
        i+=len(tr)
        j+=len(va)
    state=pd.read_parquet(STATE)
    state=state[(state.variant==v)&(state.fold==fold[0])]
    if exp in ("matched","pilot"):
        # Share technical predictors between the matched pair. Fit extras only on matched rows.
        sampled=np.linspace(0,len(X)-1,min(len(X),2688),dtype=int)
        sample=pd.DataFrame(X[sampled].astype(float),columns=cols)
        state=select(sample)[0]
        if exp=="matched" and "enriched" in v:
            from ml.feature_registry import NAMES
            base=[k for k in cols if k in NAMES[:266]]
            common=select(sample[base])[0]
            state=pd.concat([common,state[~state.feature.isin(base)]],ignore_index=True)
    chosen=state.feature[state.selected].tolist()
    check(chosen)
    require(chosen and set(state.feature)==set(cols),"Training selection")
    return X,V,y,w,cols,chosen,meta,info
