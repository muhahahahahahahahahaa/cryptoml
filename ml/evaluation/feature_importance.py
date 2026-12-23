import pandas as pd
import numpy as np
from ml.training.config import CLASSES,SEED
from ml.training.prediction_store import probabilities

def importance(model,name,names,V,meta,p):
    frame=pd.DataFrame(dict(feature=names))
    if name=="dummy": return frame.iloc[:0]
    if name=="logistic":
        for i,k in enumerate(CLASSES): frame[k]=model.coef_[i]
        score=abs(model.coef_).mean(0)
    elif name=="lightgbm":
        score=model.booster_.feature_importance("gain")
        frame["splits"]=model.booster_.feature_importance("split")
        frame["gain"]=score
    elif name=="xgboost":
        for field,t in [("splits","weight"),("gain","total_gain")]:
            values=model.get_booster().get_score(importance_type=t)
            frame[field]=[values.get("f"+str(i),0.) for i in range(len(names))]
        score=frame.gain.to_numpy()
    else:
        score=model.feature_importances_
        frame["prediction_values_change"]=score
    frame["importance"]=score/(np.sum(score) or 1.)
    # Synchronized one-day rotations on up to 14 common UTC days of validation.
    day=86400000
    t=meta.decision_time.to_numpy()
    ix=np.flatnonzero(t<t.min()+14*day)
    lookup=pd.MultiIndex.from_arrays([meta.symbol.iloc[ix],t[ix]])
    src=lookup.get_indexer(pd.MultiIndex.from_arrays([meta.symbol.iloc[ix],t[ix]+7*day]))
    left=ix[src>=0]
    right=ix[src[src>=0]]
    rows=np.r_[left,right]
    if len(rows):
        y=pd.Categorical(meta.actual_class.iloc[rows],categories=CLASSES).codes
        def loss(q): return -np.log(np.maximum(q[np.arange(len(y)),y],1e-15)).mean()
        for k in np.argsort(-score)[:3]:
            values=V[rows].copy()
            values[:,k]=V[np.r_[right,left],k]
            frame.loc[k,"block_permutation"]=loss(probabilities(model,values))-loss(p[rows])
        frame["permutation_n"]=len(rows)
    return frame
