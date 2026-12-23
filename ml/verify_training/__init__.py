"""Check stored probabilities against exact expected development keys."""
from ml.training.config import BASE,plans,require,load,PROBS,fingerprint,DATA,sha
from ml.training.checkpoint import paths,valid
from ml.training.fold_runner import materialize
from ml.training.prediction_store import check_oof
from ml.training.experiment_registry import verify_sources,identity
from ml.evaluation.metrics import basic
import pandas as pd
import numpy as np
from ml.training.config import CLASSES

def verify(pilot=False):
    sig=fingerprint(identity(verify_sources()))
    matched={}
    count=total=0
    for exp,v,fold,names in plans(pilot):
        expected,info=materialize(exp,v,fold,False)
        if exp=="matched":
            key=(v.split("_")[-1],fold[0])
            require(matched.setdefault(key,info)==info,"Different matched rows")
        for name in names:
            key="/".join([exp,v,fold[0],name])
            require(valid(key,sig),"Invalid checkpoint "+key)
            files=paths(key)
            a=load(files["metrics"])
            r=pd.read_parquet(files["predictions"])
            check_oof(r,fold)
            pd.testing.assert_frame_equal(expected,r[expected.columns],check_dtype=False)
            require(all(a[k]==x for k,x in info.items()),"Split metadata")
            for k in ("experiment_id","variant","fold_id","model_name"):
                require(r[k].eq(a[k]).all(),"Provenance")
            require([a[k] for k in ("experiment_id","variant","fold_id","model_name")]==key.split("/"),"Run key")
            y=pd.Categorical(r.actual_class,categories=CLASSES).codes
            for k,x in basic(y,r[PROBS].to_numpy()).items():
                require(abs(a[k]-x)<1e-10,"Metric mismatch")
            count+=1
            total+=len(r)
        print("Verified",exp,v,fold[0],count,total,flush=True)
    return sig
