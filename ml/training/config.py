import os
for env in ("OPENBLAS_NUM_THREADS","MKL_NUM_THREADS","OMP_NUM_THREADS","NUMEXPR_NUM_THREADS"):
    os.environ[env]="4"
from ml.config import DATA,CFG,PRIMARY,VARIANTS
from ml.walk_forward import calendar
from pathlib import Path
import hashlib,json
import pyarrow as pa
pa.set_cpu_count(4)
pa.set_io_thread_count(4)

BASE=DATA/"experiments"/"baseline_v1"
SEED=9300
NAMES=("dummy","logistic","lightgbm","xgboost","catboost")
CLASSES=("TP_FIRST","SL_FIRST","TIMEOUT")
PROBS=["p_tp","p_sl","p_timeout"]
TOL=1e-6
BLOCK_DAYS=(1,7,28)
STATE=DATA/"registry/v1/selection.parquet"
def require(condition,reason):
    if not condition:
        raise ValueError(reason)

def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True).encode()).hexdigest()

def plans(pilot=False):
    if pilot:
        yield "pilot","spot_long",next(calendar("spot")),NAMES
        return
    for exp in ("primary","matched","weighted"):
        for v in VARIANTS:
            if exp=="matched" and v=="spot_long": continue
            for fold in calendar(v.split("_")[0]):
                if exp=="weighted" and fold[0]!="2025-06": continue
                yield exp,v,fold,("logistic",) if exp=="weighted" else NAMES
