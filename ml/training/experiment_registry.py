from .config import (DATA,CFG,STATE,VARIANTS,PRIMARY,CLASSES,SEED,BASE,Path,plans,
                     require,sha,load,calendar,fingerprint)
from dataclasses import asdict
import importlib.metadata as meta
import sys
from pathlib import PureWindowsPath
from ml.config import ROOT
from ml.relocation import compatible_code

def local_path(key, base=ROOT):
    path=PureWindowsPath(key)
    if path.is_absolute():
        for root in (ROOT, PureWindowsPath(r"C:\Users\Temka\CryptoML")):
            if path.is_relative_to(root):
                path=path.relative_to(root)
                base=ROOT
                break
    require(not path.anchor and ".." not in path.parts and ":" not in str(path), "Unsafe path "+key)
    result=base.joinpath(*path.parts).resolve()
    require(result.is_relative_to(base) and result.is_relative_to(ROOT),"Outside project "+key)
    return result

def refs(v):
    return [load(p) for p in sorted((DATA/v/"v1").glob("*.json"))]

def verify_sources():
    # Only development artifacts. Never open timestamps.parquet or upstream archives.
    src=DATA/"manifests/v1/experiment.json"
    j=load(src)
    require(j["lock"]==CFG.lock and j["end"]==CFG.final_end,"Frozen calendar")
    seen=set()
    for key,digest in j["files"].items():
        p=local_path(key)
        require(p in (STATE,STATE.with_name("registry.parquet")) or
                (p.parent==ROOT/"reports" and p.name.startswith("ml_")), "Unexpected file "+key)
        require(p not in seen and sha(p)==digest,"Fingerprint "+key)
        seen.add(p)
    require(STATE in seen,"Frozen selection")
    for m in ("spot","futures"):
        require(j["calendar"][m]==[list(f) for f in calendar(m)],"Calendar")
    require(len(j["checkpoints"])==14,"Unexpected partitions")
    files=set()
    for key,digest in j["checkpoints"].items():
        p=local_path(key)
        require(p not in seen and p.is_relative_to(DATA/"checkpoints/v1") and
                p.suffix==".json" and sha(p)==digest,"Checkpoint "+key)
        seen.add(p)
        item=load(p)
        require(item["signature"]["settings"]==asdict(CFG),"Configuration")
        for k,h in item["files"].items():
            if PureWindowsPath(k).name.lower()=="timestamps.parquet": continue
            target=local_path(k,DATA)
            require(target.is_relative_to(DATA) and sha(target)==h,"Fingerprint "+k)
            files.add(k)
        print("Verified development files",p.parent.name,p.stem,flush=True)
    for v in VARIANTS:
        rr=refs(v)
        require(len(rr)==7 and len({ref["symbol"] for ref in rr})==7,"Universe")
        for r in rr:
            require(f'{v}/v1/{r["symbol"]}.json' in files and r["features"] in files and
                    r["targets"] in files and r["barrier_config_id"]==PRIMARY and r["variant"]==v,"Lineage")
    return sha(src)

def identity(source):
    versions={p:meta.version(p) for p in "numpy pandas pyarrow scipy scikit-learn lightgbm xgboost catboost joblib psutil threadpoolctl".split()}
    code={str(p):sha(p) for k in ("training","models","evaluation","train_baselines")
          for p in sorted((Path("ml")/k).glob("*.py"))}
    for name in ("config","feature_selection","feature_registry","walk_forward","purging"):
        p=Path("ml")/(name+".py")
        code[str(p)]=sha(p)
    return dict(source=source,versions=versions,python=sys.version,code=compatible_code(code),seed=SEED,
                classes=CLASSES,barrier=PRIMARY,threads=4,lock=CFG.lock,early_stopping=False,
                weighted="logistic 2025-06 all variants",matched="all models comparable train and validation")

