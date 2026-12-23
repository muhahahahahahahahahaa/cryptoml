"""OOF-only evaluation. Each pooled calculation reads a single model-family at a time."""
from ml.training.config import (BASE,CLASSES,PROBS,NAMES,plans,require,load,DATA,sha,fingerprint)
from ml.training.checkpoint import paths,valid,pending,commit
from ml.training.experiment_registry import identity
from ml.training.prediction_store import check_oof
from ml.training.fold_runner import materialize
from ml.evaluation.metrics import metrics,losses
from ml.evaluation.probability_analysis import curves
from ml.evaluation.comparison import paired
from ml.config import REPORT
import numpy as np
import pandas as pd
import json
from .dashboard import html

FILES="model_leaderboard fold_metrics class_metrics confusion_matrices probability_bins calibration_diagnostics feature_importance feature_stability matched_futures_comparison training_resources training_leakage_audit".split()
TAGS=["experiment_id","variant","model_name","symbol"]
def key(exp,v,f,name):
    return "/".join((exp,v,f,name))

def read(exp,v,f,name):
    return pd.read_parquet(paths(key(exp,v,f,name))["predictions"],
        columns=["sample_id","symbol","decision_time","actual_class",*PROBS])

def score(frame):
    y=pd.Categorical(frame.actual_class,categories=CLASSES).codes
    p=frame[PROBS].to_numpy(float)
    return y,p,losses(y,p)

def compare(frame,other):
    require(np.array_equal(frame.sample_id,other.sample_id) and np.array_equal(
        frame.actual_class,other.actual_class),"Nonidentical comparison")
    y,p,x=score(frame)
    _,q,z=score(other)
    cand=(p*p).sum(1)-2*p[np.arange(len(y)),y]+1
    ref=(q*q).sum(1)-2*q[np.arange(len(y)),y]+1
    return z-x,z,ref,cand

def comparisons(frame,other,pooled):
    delta,loss,ref,cand=compare(frame,other)
    return dict(log_loss_improvement=delta.mean(),relative_improvement=delta.mean()/loss.mean(),
        brier_skill=1-cand.mean()/ref.mean(),**(paired(frame.decision_time.to_numpy(),delta) if pooled else {}))

def available(pilot,sig,complete):
    found={}
    for exp,v,fold,names in plans(pilot):
        for name in names:
            k=key(exp,v,fold[0],name)
            if valid(k,sig):
                found.setdefault((exp,v,name),[]).append(fold)
            elif complete:
                raise ValueError("Missing "+k)
    return found

def report(pilot=False,complete=True):
    if complete:
        from ml.verify_training import verify
        sig=verify(pilot)
    else:
        sig=fingerprint(identity(sha(DATA/"manifests/v1/experiment.json")))
    found=available(pilot,sig,complete)
    require(found,"No completed runs")
    boards,folds,classes,confusion,bins,diagnostics,imp,stability,matched,resources,leaks=[[] for _ in FILES]
    def evaluate(frame,prior,tags,pooled):
        y,p,_=score(frame)
        basic,detail,matrix=metrics(y,p)
        row=dict(**tags,**basic,**comparisons(frame,prior,pooled and tags["symbol"]=="ALL"))
        for k,item in enumerate(detail):
            classes.append(dict(**tags,**item))
            confusion.append(dict(**tags,actual=CLASSES[k],**dict(zip(CLASSES,matrix[k]))))
        for b in curves(y,p):
            bins.append(dict(**tags,**b))
        diagnostics.append(dict(**tags,n=len(y),top_ece=basic["ece"],brier=basic["brier"]))
        return row
    for (exp,v,name),series in found.items():
        print("Reporting",exp,v,name,flush=True)
        all_frames=[]
        all_priors=[]
        comparison=[]
        local=[]
        measures=[]
        for fold in series:
            f=fold[0]
            k=key(exp,v,f,name)
            files=paths(k)
            info=load(files["metrics"])
            tags=dict(experiment_id=exp,variant=v,model_name=name,fold_id=f)
            resources.append({**info,"status":"verified" if complete else "checkpoint"})
            leaks.append(dict(**tags,**{n:info[n] for n in ("train","validation","max_train_end","min_validation",
                "max_validation_end","validation_start","validation_end","train_hash","validation_hash")},
                overlap=int(info["max_train_end"]>=fold[2]),outer_early_stopping=False,full_replay=complete))
            if not complete:
                expected,audit=materialize(exp,v,fold,False)
                original=pd.read_parquet(files["predictions"])
                check_oof(original,fold)
                pd.testing.assert_frame_equal(original[expected.columns],expected,check_dtype=False)
                require(all(info[n]==val for n,val in audit.items()),"Split mismatch")
            frame=read(exp,v,f,name)
            prior=read("primary" if exp=="weighted" else exp,v,f,"dummy")
            all_frames.append(frame)
            all_priors.append(prior)
            if name!="dummy":
                a=pd.read_parquet(files["feature_importance"]).assign(**tags)
                imp.append(a)
                measures.append(a.set_index("feature").importance.rename(f))
            for symbol,indices in [("ALL",np.arange(len(frame))),*frame.groupby("symbol").indices.items()]:
                row=evaluate(frame.iloc[indices],prior.iloc[indices],dict(**tags,symbol=symbol),False)
                local.append(row)
                folds.append(row)
            if exp in ("primary","matched") and "enriched" in v:
                technical=v.replace("enriched","technical")
                if (exp,technical,name) not in found: continue
                ref=read(exp,technical,f,name)
                other=load(paths(key(exp,technical,f,name))["metrics"])
                require(info["validation_hash"]==other["validation_hash"] and
                        info["train_hash"]==other["train_hash"],"Unmatched Futures")
                comparison.append(ref)
                matched.append(dict(**tags,n=len(ref),train=info["train"],**comparisons(frame,ref,False)))
            elif exp=="weighted":
                ref=read("primary",v,f,name)
                comparison.append(ref)
        frame=pd.concat(all_frames,ignore_index=True)
        prior=pd.concat(all_priors,ignore_index=True)
        require(not frame.sample_id.duplicated().any(),"Duplicate OOF")
        summary=pd.DataFrame(local)
        for symbol,indices in [("ALL",np.arange(len(frame))),*frame.groupby("symbol").indices.items()]:
            tags=dict(experiment_id=exp,variant=v,model_name=name,fold_id="pooled",symbol=symbol)
            row=evaluate(frame.iloc[indices],prior.iloc[indices],tags,True)
            z=summary[summary.symbol==symbol]
            row.update(folds=len(z),wins=int((z.log_loss_improvement>0).sum()),worst=z.log_loss.max(),
                       median=z.log_loss.median(),sd=z.log_loss.std(ddof=0))
            for field in ("log_loss","brier","accuracy","balanced_accuracy","macro_f1","weighted_f1","ece","log_loss_improvement"):
                row["equal_fold_"+field]=z[field].mean()
            if exp=="weighted" and symbol=="ALL":
                row["vs_unweighted"]=comparisons(frame,pd.concat(comparison,ignore_index=True),True)["log_loss_improvement"]
            boards.append(row)
        if comparison and exp!="weighted" and len(comparison)==len(series):
            matched.append(dict(experiment_id=exp,variant=v,model_name=name,fold_id="pooled",n=len(frame),
                              **comparisons(frame,pd.concat(comparison,ignore_index=True),True)))
        if measures:
            w=pd.concat(measures,axis=1)
            for feature,values in w.iterrows():
                stability.append(dict(experiment_id=exp,variant=v,model_name=name,feature=feature,
                    folds_present=values.count(),importance_mean=values.mean(),importance_sd=values.std(ddof=0),
                    rank_mean=w.rank(ascending=False).loc[feature].mean()))
        del frame,prior,all_frames,all_priors,comparison
    for v in sorted(set(k[1] for k in found)):
        path=BASE/"manifests"/(v+"_stability.json")
        if not pilot and path.exists():
            for r in load(path):
                stability.append(dict(experiment_id="primary",variant=v,model_name="selection",fold_id="2025-06",
                                    **r))
    for path in (BASE/"logs").glob("*/*/*/*.json"):
        exp,v,f,name=path.relative_to(BASE/"logs").with_suffix("").parts
        if (exp=="pilot")==pilot and not valid(key(exp,v,f,name),sig):
            resources.append(dict(experiment_id=exp,variant=v,fold_id=f,model_name=name,status="failed",reason=load(path)["error"]))
    frames=[pd.DataFrame(a) for a in [boards,folds,classes,confusion,bins,diagnostics]]
    frames.append(pd.concat(imp,ignore_index=True) if imp else pd.DataFrame(columns=["feature","importance"]))
    frames.extend([pd.DataFrame(stability),pd.DataFrame(matched,columns=["experiment_id","variant","model_name",
        "fold_id","n","train","log_loss_improvement","relative_improvement","brier_skill","lo_1d","hi_1d",
        "lo_7d","hi_7d","lo_28d","hi_28d"]),pd.DataFrame(resources),pd.DataFrame(leaks)])
    publish(frames,pilot,complete)

def publish(frames,pilot,complete):
    root=REPORT/("training_pilot" if pilot else "training_partial") if pilot or not complete else REPORT
    paths=[root/("ml_"+k+".csv") for k in FILES]+[root/"ml_training_dashboard.html"]
    pairs=pending(paths)
    for stage,table in zip(pairs,frames):
        table.to_csv(stage[0],index=False)
        if len(table) and len(pd.read_csv(stage[0]))!=len(table):
            raise ValueError("Bad report")
    pairs[-1][0].write_text(html(frames,pilot,complete),encoding="utf8")
    commit(pairs)
    print("Published",root,len(frames[10]),"runs",flush=True)
