import numpy as np
import pandas as pd
from .config import CLASSES,PROBS,TOL,require,PRIMARY,CFG

def probabilities(model,x):
    order=list(model.classes_)
    require(sorted(order)==[0,1,2],"Class mapping")
    p=np.asarray(model.predict_proba(x),float)[:,[order.index(k) for k in range(3)]]
    validate(p)
    return p/p.sum(axis=1,keepdims=True)

def validate(p):
    require(p.ndim==2 and p.shape[1]==3 and np.isfinite(p).all() and
            (p>=0).all() and (p<=1).all() and (abs(p.sum(axis=1)-1)<=TOL).all(),"Invalid probability")

def check_oof(r,fold):
    _,_,start,end=fold
    require(end<=CFG.lock and not r.sample_id.duplicated().any() and r.decision_time.ge(start).all()
        and r.label_end_time.lt(end).all() and (r.label_end_time>=r.decision_time).all()
        and r.actual_class.isin(CLASSES).all() and r.barrier_config_id.eq(PRIMARY).all(),"Invalid OOF")
    p=r[PROBS].to_numpy()
    validate(p)
    require(np.array_equal(r.predicted_class,np.array(CLASSES)[p.argmax(1)]),"Argmax")

def make_oof(meta,p,exp,v,fold,name):
    r=meta.copy()
    r[PROBS]=p
    r["predicted_class"]=np.array(CLASSES)[p.argmax(1)]
    r["experiment_id"],r["variant"],r["fold_id"],r["model_name"]=exp,v,fold[0],name
    check_oof(r,fold)
    return r
