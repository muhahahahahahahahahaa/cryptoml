"""Serial, restartable development training. Invoke with python -m ml.train_baselines."""
from ml.training.config import BASE,DATA,plans,require,fingerprint,sha,load
from ml.training.checkpoint import paths
from ml.training.experiment_registry import identity,verify_sources
from ml.training.checkpoint import valid,atomic_json
from ml.training.fold_runner import materialize
from ml.training.trainer import fit_one
from ml.evaluation.stability import audit
import argparse,gc,time,shutil,traceback

def run(pilot=False):
    start=time.perf_counter()
    BASE.mkdir(parents=True,exist_ok=True)
    free=shutil.disk_usage(BASE).free
    require(free>(2 if pilot else 10)*2**30,"Insufficient disk space")
    source=verify_sources()
    config=identity(source)
    sig=fingerprint(config)
    manifest=BASE/"manifests"/(sig+".json")
    if manifest.exists():
        require(fingerprint(load(manifest))==sig,"Experiment manifest mismatch")
    else:
        require(not any((BASE/"checkpoints").rglob("*.json")),"Experiment identity changed or manifest missing")
        atomic_json(manifest,config)
    failed=[]
    for exp,v,fold,models in plans(pilot):
        prefix="/".join([exp,v,fold[0]])
        names=[name for name in models if not valid(prefix+"/"+name,sig)]
        if not names: continue
        for name in names:
            key=prefix+"/"+name
            require(not any(p.exists() for p in paths(key).values()),"Invalid or incomplete artifacts "+key)
        require(sha(DATA/"manifests/v1/experiment.json")==source,"Manifest changed")
        print("Loading",prefix,flush=True)
        material=materialize(exp,v,fold)
        print("Training",material[-1],flush=True)
        if exp=="primary" and fold[0]=="2025-06":
            tests=audit(material[0],material[4],material[5])
            atomic_json(BASE/"manifests"/(v+"_stability.json"),tests)
        for name in names:
            key=prefix+"/"+name
            require(shutil.disk_usage(BASE).free>2**30,"Insufficient disk")
            try:
                fit_one(key,sig,exp,v,fold,name,material)
            except Exception as exc:
                atomic_json(BASE/"logs"/(key+".json"),dict(error=str(exc),trace=traceback.format_exc()))
                print("FAILED",key,repr(exc),flush=True)
                failed.append(key)
                if pilot or len(failed)>=3: raise
            gc.collect()
        del material
        gc.collect()
    print("Elapsed",time.perf_counter()-start,"failures",failed,flush=True)
    require(not failed,"Incomplete experiment")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--pilot",action="store_true")
    run(parser.parse_args().pilot)
