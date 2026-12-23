"""Independent read-only CryptoML observer. No training module imports."""
from collections import Counter, defaultdict, deque
import csv
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import threading
import time

try:
    import psutil
except ImportError:
    psutil = None

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / "data/ml/experiments/baseline_v1"
ADDRESS = ("127.0.0.1", 8010)
MODELS = ("dummy", "logistic", "lightgbm", "xgboost", "catboost")
VARIANTS = ("spot_long", "futures_technical_long", "futures_technical_short",
            "futures_enriched_long", "futures_enriched_short")
SUFFIX = {"models": ".joblib", "predictions": ".parquet", "metrics": ".json",
          "feature_importance": ".parquet"}
LOCK = 1764547200000
HEX = re.compile("[0-9a-f]{64}")
MB = 1024**2


def plan():
    """Frozen baseline_v1 plan from ml/training/config.py and ml/walk_forward.py."""
    for phase in ("primary", "matched", "weighted"):
        for variant in VARIANTS:
            if phase == "matched" and variant == "spot_long":
                continue
            first = 2019 if variant == "spot_long" else 2021
            for year in range(first, 2025):
                for fold in (f"{year}-12", f"{year+1}-06"):
                    if phase == "weighted" and fold != "2025-06":
                        continue
                    for model in (("logistic",) if phase == "weighted" else MODELS):
                        yield "/".join((phase, variant, fold, model))


PLAN = tuple(plan())
PILOT = {"pilot/spot_long/2019-12/"+n for n in MODELS}


def stamp(p):
    st = p.stat()
    return st.st_mtime_ns, st.st_size, st.st_ino


def safe(path, base):
    if not path.resolve().is_relative_to(base.resolve()):
        raise ValueError("Outside experiment")
    return path


def finite(x):
    return type(x) in (float, int) and math.isfinite(x)


def sizes():
    # Aggregate train counts only. No raw labels, features or holdout files.
    counts = Counter()
    try:
        with (ROOT/"reports/ml_fold_summary.csv").open(encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["role"] == "train" and int(r["validation_end"]) <= LOCK:
                    for phase in ("primary", "matched", "weighted"):
                        counts[(phase, r["variant"], r["fold"])] += int(
                            r["comparable" if phase == "matched" else "count"])
    except (OSError, ValueError, KeyError):
        return {}
    return counts


class Experiment:
    def __init__(self, base=BASE):
        self.base = base
        self.cache = {}
        self.counts = sizes()
        self.reports = None

    def published(self, done):
        """Optional OOF diagnostics. Only accept a complete, matching report set."""
        if self.base != BASE:
            return
        for root in (ROOT/"reports",ROOT/"reports/training_partial"):
            paths = [root/("ml_"+s+".csv") for s in
                     ("training_leakage_audit","fold_metrics","class_metrics")]
            try:
                stamps = tuple(stamp(safe(path, root)) for path in paths)
                if any(size > 16*MB for _,size,_ in stamps):
                    continue
                if not self.reports or self.reports[0] != stamps:
                    tables = []
                    for path in paths:
                        with path.open(encoding="utf-8-sig",newline="") as f:
                            grouped = defaultdict(list)
                            for row in csv.DictReader(f):
                                if row.get("symbol","ALL") == "ALL":
                                    key = "/".join(row[k] for k in
                                          ("experiment_id","variant","fold_id","model_name"))
                                    if key in PLAN:
                                        grouped[key].append(row)
                            tables.append(grouped)
                    if stamps != tuple(stamp(path) for path in paths):
                        continue
                    self.reports = stamps,tables
                audit,folds,classes = self.reports[1]
                for key,m in done.items():
                    if len(audit[key])!=1 or len(folds[key])!=1:
                        continue
                    if any(audit[key][0][k]!=m[k] for k in ("validation_hash","train_hash")):
                        continue
                    row=folds[key][0]
                    if int(row["n"])!=m["validation"] or not math.isclose(float(row["log_loss"]),m["log_loss"]):
                        continue
                    for k in ("balanced_accuracy","macro_f1"):
                        if row[k] and 0<=float(row[k])<=1:
                            m[k]=float(row[k])
                    auc={a["label"]:float(a["auc"]) for a in classes[key] if a["auc"]}
                    if set(auc)=={"TP_FIRST","SL_FIRST","TIMEOUT"} and all(0<=x<=1 for x in auc.values()):
                        m["roc_auc"]=statistics.mean(auc.values())
                return
            except (OSError,ValueError,TypeError,KeyError,csv.Error):
                continue

    def read(self, p, metric_hash=None, binary=False):
        safe(p, self.base)
        before = stamp(p)
        if not 0 < before[1] <= (16*MB if binary else MB):
            raise ValueError("Empty or oversized file")
        if p not in self.cache or self.cache[p][0] != before:
            # Stream only bounded artifacts on first sight/change. Never deserialize.
            if binary:
                with p.open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
                data = None
            else:
                raw = p.read_bytes()
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError("Bad JSON")
                digest = hashlib.sha256(raw).hexdigest()
            if stamp(p) != before:
                raise ValueError("Write in progress")
            self.cache[p] = before, digest, data
        _, digest, data = self.cache[p]
        if metric_hash is not None and digest != metric_hash:
            raise ValueError("Checksum mismatch")
        return data

    def signature(self):
        files = [p for p in (self.base/"manifests").glob("*.json") if HEX.fullmatch(p.stem)]
        if not files:
            return None
        p = max(files, key=lambda file: stamp(file)[0])
        meta = self.read(p)
        sig = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
        if sig != p.stem or meta.get("lock") != LOCK or meta.get("barrier") != "atr-risk-16b-v1":
            raise ValueError("Unexpected manifest")
        return sig

    def completed(self, key, path, sig):
        j = self.read(path)
        if not sig or j.get("signature") != sig:
            raise ValueError("Wrong signature")
        hashes = j["files"]
        paths = {name: self.base/name/(key+suffix) for name, suffix in SUFFIX.items()}
        if not isinstance(hashes, dict) or not all(HEX.fullmatch(str(hashes.get(n))) for n in paths):
            raise ValueError("Missing checksum")
        m = self.read(paths["metrics"], hashes["metrics"])
        if [m[k] for k in ("experiment_id","variant","fold_id","model_name")] != key.split("/"):
            raise ValueError("Wrong metric identity")
        if not (m["max_train_end"] < m["validation_start"] <= m["min_validation"]
                <= m["max_validation_end"] < m["validation_end"] <= LOCK):
            raise ValueError("Invalid clock")
        for k in ("log_loss","brier","accuracy","train","validation","training_seconds","seconds"):
            if not finite(m[k]) or m[k] < 0:
                raise ValueError("Invalid metric")
        if not m["train"] or not m["validation"] or m["accuracy"]>1 or m["brier"]>2:
            raise ValueError("Invalid range")
        for name,p in paths.items():
            if name != "metrics":
                self.read(p, hashes[name], True)
        if stamp(path) != self.cache[path][0]:
            raise ValueError("Checkpoint changing")
        return {k:m[k] for k in ("log_loss","brier","accuracy","train","validation","training_seconds",
                 "seconds","validation_hash","train_hash")} | {
            k:m[k] if finite(m.get(k)) else None for k in ("balanced_accuracy","macro_f1","roc_auc")}

    def scan(self):
        sig = self.signature()
        done, failed, invalid, extra, events = {}, set(), set(), Counter(), []
        for folder in ("checkpoints","logs"):
            root = self.base/folder
            for p in root.glob("*/*/*/*.json"):
                key = p.relative_to(root).with_suffix("").as_posix()
                if key not in PLAN:
                    if folder=="checkpoints":
                        if key in PILOT:
                            try:
                                self.completed(key,p,sig)
                                extra["pilot"] += 1
                            except (ValueError,KeyError,TypeError,OSError):
                                extra["pilot_invalid"] += 1
                        else:
                            extra["other"] += 1
                    continue
                try:
                    ts = stamp(p)[0]/1e9
                    if folder=="logs":
                        if not isinstance(self.read(p).get("error"),str):
                            continue
                        if key not in done:
                            failed.add(key)
                        events.append((ts,"failed",key))
                    else:
                        done[key] = self.completed(key,p,sig) | {"time":ts}
                        events.append((ts,"complete",key))
                except (ValueError,KeyError,TypeError,OSError,OverflowError):
                    if folder=="checkpoints":
                        invalid.add(key)
                        events.append((time_or_zero(p),"invalid",key))
        self.published(done)
        states = {k:("done" if k in done else "invalid" if k in invalid else
                     "failed" if k in failed else "pending") for k in PLAN}
        failed -= invalid
        durations = defaultdict(list)
        for k,r in done.items():
            durations[k.split("/")[-1]].append(r["training_seconds"])
        return dict(scanned=time.time(),signature=sig,states=states,done=done,extra=extra,
                    failed=len(failed),invalid=len(invalid),events=sorted(events,reverse=True)[:25],
                    durations={n:statistics.mean(v) for n,v in durations.items()},
                    estimate=estimate(done,self.counts))


def time_or_zero(p):
    try:
        return stamp(p)[0]/1e9
    except OSError:
        return 0


def estimate(done,counts):
    """Work time range. Never count gaps between training sessions."""
    history = defaultdict(list)
    for k,r in done.items():
        history[k.split("/")[-1]].append((r["train"],r["seconds"]))
    lo = hi = 0
    for k in PLAN:
        if k in done:
            continue
        *prefix,model = k.split("/")
        times = history[model]
        if not times:
            return None
        # Local scaling against the three nearest completed training sizes.
        n = counts.get(tuple(prefix)) or statistics.median(t for t,_ in times)
        near = sorted(times,key=lambda item:abs(item[0]-n))[:3]
        power = .3 if model=="dummy" else .8
        predicted = statistics.median(seconds*(n/train)**power for train,seconds in near)
        lo += predicted*.65
        hi += predicted*1.55
    return lo,hi


def process():
    if not psutil:
        return None,"Unknown"
    found = []
    denied = False
    for p in psutil.process_iter(["name"]):
        if not (p.info["name"] or "").lower().startswith("python"):
            continue
        try:
            args = p.cmdline()
            if "-m" not in args or args[args.index("-m")+1:][:1] != ["ml.train_baselines"]:
                continue
            if "--pilot" not in args and Path(p.cwd()).resolve()==ROOT:
                found.append((p,p.ppid()))
        except psutil.AccessDenied:
            denied = True
        except (psutil.NoSuchProcess,OSError):
            continue
    # Windows venv launchers can expose the same -m argument as their child.
    children = [p for p,_ in found if p.pid not in {parent for _,parent in found}]
    if len(children)==1:
        return children[0],"Running"
    return None,("Unknown" if denied or children else "Stopped")


def gpu():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        line = subprocess.check_output([exe,"--query-gpu=utilization.gpu,memory.used,memory.total",
                    "--format=csv,noheader,nounits"],text=True,timeout=2,stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)).splitlines()[0]
        return [int(v.strip()) for v in line.split(",")]
    except (OSError,ValueError,IndexError,subprocess.SubprocessError):
        return None


class Resources:
    def __init__(self):
        self.proc = None
        self.history = deque(maxlen=360)

    def sample(self):
        p,status = process()
        now=time.time()
        du=shutil.disk_usage(ROOT)
        out=dict(time=now,status=status,disk=[du.used,du.total,du.free],gpu=gpu())
        if psutil:
            mem=psutil.virtual_memory()
            out.update(cpu=psutil.cpu_percent(),ram=[mem.total-mem.available,mem.total,mem.available])
            try:
                sensors=psutil.sensors_temperatures()
                temps=[t.current for name,items in sensors.items() if name in ("coretemp","k10temp","cpu_thermal")
                       for t in items if finite(t.current)]
                if temps:
                    out["temperature"]=max(temps)
            except (AttributeError,OSError,RuntimeError):
                pass
            if p:
                try:
                    same=p==self.proc
                    if not same:
                        self.proc=p
                    cpu=self.proc.cpu_percent()
                    out.update(pid=p.pid,started=p.create_time(),rss=p.memory_info().rss,
                               process_cpu=cpu if same else None)
                except psutil.Error:
                    out["status"]="Unknown"
            else:
                self.proc=None
            self.history.append((now,out["cpu"],mem.percent))
        return out | {"history":list(self.history)}


def status(resources,experiment):
    current=last=None
    successes=experiment.get("done",{})
    if successes:
        last=max(successes,key=lambda k:successes[k]["time"])
    if resources.get("status")=="Running" and experiment.get("signature") and not experiment.get("error"):
        current=next((k for k,v in experiment["states"].items() if v=="pending"),None)
    return dict(current=current,last=last)


SNAPSHOTS={}


def refresh(name,period,fn):
    while True:
        start=time.monotonic()
        try:
            SNAPSHOTS[name]=fn()
        except Exception as e:
            SNAPSHOTS[name]={**SNAPSHOTS.get(name,{}),"error":type(e).__name__}
        time.sleep(max(1,period-(time.monotonic()-start)))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Host") not in ("127.0.0.1:8010","localhost:8010"):
            return self.send_error(403)
        static={"/":("dashboard.html","text/html"),"/dashboard.css":("dashboard.css","text/css"),
                "/dashboard.js":("dashboard.js","text/javascript")}
        if self.path in static:
            name,mime=static[self.path]
            body=(HERE/name).read_bytes()
        elif self.path in ("/api/resources","/api/progress"):
            key=self.path.split("/")[-1]
            data=SNAPSHOTS.get(key,{})
            if key=="resources":
                data=data | status(data,SNAPSHOTS.get("progress",{}))
            mime="application/json"
            body=json.dumps(data,allow_nan=False,separators=(",",":")).encode()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self,*args):
        pass


if __name__=="__main__":
    with ThreadingHTTPServer(ADDRESS,Handler) as server:
        for job in (("resources",5,Resources().sample),("progress",15,Experiment().scan)):
            threading.Thread(target=refresh,args=job,daemon=True).start()
        print("CryptoML monitor at http://127.0.0.1:8010",flush=True)
        server.serve_forever()
