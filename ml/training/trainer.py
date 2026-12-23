from .config import require,CLASSES,BASE
from .prediction_store import probabilities,make_oof
from .resource_monitor import Monitor
from .checkpoint import publish
from ml.models.factory import model
from ml.evaluation.feature_importance import importance
from ml.evaluation.metrics import basic
import numpy as np
import pandas as pd
import time,warnings
from sklearn.exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits

def logistic_input(X,V):
    med=np.empty(X.shape[1])
    mean=med.copy()
    scale=med.copy()
    for j in range(X.shape[1]):
        a=X[:,j]
        med[j]=np.nanmedian(a)
        require(np.isfinite(med[j]),"Empty training column")
        a[np.isnan(a)]=med[j]
        mean[j]=a.mean(dtype=float)
        scale[j]=a.std(dtype=float) or 1.
        b=V[:,j]
        b[np.isnan(b)]=med[j]
        for z in (a,b):
            z-=mean[j]
            z/=scale[j]
    return dict(median=med,mean=mean,scale=scale)

def fit_one(key,sig,exp,v,fold,name,material):
    X,V,y,w,cols,chosen,meta,audit=material
    with Monitor() as monitor:
        idx=[cols.index(k) for k in chosen]
        train=np.ascontiguousarray(X[:,idx])
        val=np.ascontiguousarray(V[:,idx])
        params=logistic_input(train,val) if name=="logistic" else {}
        estimator=model(name)
        start=time.perf_counter()
        with threadpool_limits(limits=4),warnings.catch_warnings(record=True) as log:
            warnings.simplefilter("always",ConvergenceWarning)
            estimator.fit(train,y,sample_weight=w)
            train_seconds=time.perf_counter()-start
            del train
            start=time.perf_counter()
            p=probabilities(estimator,val)
            predict_seconds=time.perf_counter()-start
            imp=importance(estimator,name,chosen,val,meta,p)
        oof=make_oof(meta,p,exp,v,fold,name)
        if name=="dummy":
            np.testing.assert_allclose(p[0],np.bincount(y)/len(y))
        converged=not any(issubclass(z.category,ConvergenceWarning) for z in log)
        actual=pd.Categorical(oof.actual_class,categories=CLASSES).codes
        info=dict(**audit,**basic(actual,p),experiment_id=exp,variant=v,fold_id=fold[0],
            model_name=name,training_seconds=train_seconds,prediction_seconds=predict_seconds,
            converged=converged,feature_count=len(chosen),configuration=str(estimator.get_params()),
            iterations=int(np.max(estimator.n_iter_)) if name=="logistic" else 300 if name!="dummy" else 0)
    info.update(monitor.stats)
    bundle=dict(model=estimator,classes=CLASSES,features=chosen,preprocessing=params,signature=sig)
    publish(key,sig,bundle,oof,info,imp)
    print(key,round(info["log_loss"],6),round(info["seconds"],1),"s",round(info["peak_mib"]),"MiB",converged,flush=True)
