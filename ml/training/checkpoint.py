from .config import BASE,require,load,sha
from collectors.resume_futures_features import pending,commit
import json

def paths(key):
    return {k:BASE/k/(key+ext) for k,ext in dict(models=".joblib",predictions=".parquet",
        metrics=".json",feature_importance=".parquet",checkpoints=".json").items()}

def valid(key,sig):
    files=paths(key)
    js=files.pop("checkpoints")
    if not js.exists(): return False
    j=load(js)
    return j.get("signature")==sig and all(p.is_file() and sha(p)==j["files"].get(k) for k,p in files.items())

def publish(key,sig,bundle,oof,info,importance):
    import joblib
    import pandas as pd
    files=paths(key)
    pairs=pending(files.values())
    temp={k:p[0] for k,p in zip(files,pairs)}
    joblib.dump(bundle,temp["models"],compress=2)
    oof.to_parquet(temp["predictions"],index=False,compression="zstd")
    pd.testing.assert_frame_equal(oof,pd.read_parquet(temp["predictions"]),check_dtype=False)
    importance.to_parquet(temp["feature_importance"],compression="zstd",index=False)
    info["artifact_bytes"]=sum(t.stat().st_size for k,t in temp.items() if k not in ("metrics","checkpoints"))
    temp["metrics"].write_text(json.dumps(info,allow_nan=False))
    hashes={k:sha(t) for k,t in temp.items() if k!="checkpoints"}
    temp["checkpoints"].write_text(json.dumps(dict(signature=sig,files=hashes)))
    commit(pairs)

def atomic_json(path,obj):
    pairs=pending([path])
    pairs[0][0].write_text(json.dumps(obj,sort_keys=True,allow_nan=False))
    commit(pairs)
