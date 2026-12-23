"""Side-by-side Parquet build. A verified checkpoint is one complete feed."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import time
import json
import shutil
import hashlib

import pandas as pd
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.csv as csv
from analysis.data_quality import Gate,Pipeline,RAW
from analysis.multi_timeframe import Feed,MTFStream,SOURCE,HIGHER
from analysis.chart_patterns import ChartStream,FRAMES,PATTERNS
from collectors.mtf_features import DATA,REPORTS,PAIRS,CANDLE_LIMITS,source_path,Metrics,peak_mb
from collectors.resume_mtf import digest
from collectors.structure_features import commit
from collectors.audit_gap_policy import Audit,REPORTS as NAMES

ROOT = DATA/"v2"
BATCH = 65536


def feature(s,t):
    return ROOT/"features"/s/source_path(s,t).name


def audit(s,t):
    return ROOT/"quality"/s/feature(s,t).name


def chart(s,t):
    return ROOT/"chart_patterns"/"spot"/s/(t+".parquet")


def paths(s,t):
    files = [feature(s,t),audit(s,t)]
    if t in FRAMES:
        files += [chart(s,t),ROOT/"events"/s/(t+".parquet")]
    return files


def downstream(s):
    return [ROOT/k/"spot"/s/"15m.parquet" for k in ("mtf","research","alignment")]


def version(policy):
    parts = [hashlib.sha256(b"").hexdigest() if p.name=="futures.py" else digest(p) for p in sorted(Path("analysis").glob("*.py")) if not p.name.startswith("test") and p.name not in ("advanced_volume.py","futures_features.py")]
    parts.extend(digest(Path("collectors")/(k+".py")) for k in ("rebuild_features_v2","audit_gap_policy","verify_features_v2"))
    # Downstream-only volume code never participated in the original V2 build.
    from collectors.v2_compat import legacy_build_hash
    parts[-3] = legacy_build_hash(parts[-3])
    return hashlib.sha256((policy+"".join(parts)).encode()).hexdigest()


def checkpoint(key,files,inputs,config,build):
    journal = ROOT/"checkpoints"/(key+".json")
    journal.parent.mkdir(exist_ok=True,parents=True)
    sig = dict(config=config,inputs=[digest(p) for p in inputs],key=key)
    if journal.exists():
        saved = json.loads(journal.read_text())
        if (saved["signature"]==sig and all(p.is_file() for p in files)
                and saved["hashes"]==[digest(p) for p in files]):
            return saved["reports"]
    pending = []
    for p in files+[journal]:
        p.parent.mkdir(parents=True,exist_ok=True)
        pending.append((p.with_suffix(p.suffix+".partial"),p,p.stat() if p.exists() else None))
    staged = [v[0] for v in pending[:-1]]
    reports = build(staged)
    if sig["inputs"]!=[digest(p) for p in inputs]:
        raise ValueError("Changed input "+key)
    data = dict(signature=sig,hashes=[digest(p) for p in staged],reports=reports)
    pending[-1][0].write_text(json.dumps(data,allow_nan=False))
    commit(pending)
    return reports


def minutes(s,cutoff,policy):
    gate = Gate(s,"1m",cutoff,policy)
    parts = []
    with pq.ParquetFile(source_path(s,"1m")) as src:
        for batch in src.iter_batches(262144,columns=RAW):
            q = gate.update(batch.to_pandas())
            parts.append(q.open_time[q.valid].to_numpy())
    values = np.concatenate(parts)
    if (np.diff(values)<=0).any():
        raise ValueError("Unordered minute coverage")
    return values


def write(stack,writers,path,frame,schema=None):
    table = pa.Table.from_pandas(frame,schema=schema,preserve_index=False)
    if path not in writers:
        writers[path] = stack.enter_context(pq.ParquetWriter(path,table.schema,compression="zstd",use_dictionary=False))
    writers[path].write_table(table)


def gated(f,q):
    f = f.copy()
    f["volume"] = f.volume.where(q.valid)
    return f


def build_feed(s,t,files,cutoff,policy,lower):
    from collectors.chart_features import EVENT,outputs
    from collectors.verify_features_v2 import check_feed
    pipe = Pipeline(s,t,cutoff,policy,minutes=lower)
    metrics = Audit(s,t,cutoff)
    writers = {}
    with ExitStack() as stack:
        src = stack.enter_context(pq.ParquetFile(source_path(s,t)))
        if t in FRAMES:
            stream = ChartStream(s,t,as_of_ms=cutoff)
            events = stack.enter_context(pq.ParquetWriter(files[3],EVENT,compression="zstd"))
            oldchart = stack.enter_context(pq.ParquetFile(outputs(s,t)[0]))
            previous = oldchart.iter_batches(BATCH)
        for batch in src.iter_batches(BATCH):
            old = batch.to_pandas()
            new,q = pipe.update(old[RAW])
            if list(new)!=list(old):
                raise ValueError("Feature order")
            metrics.add(old,new,q)
            write(stack,writers,files[0],new,src.schema_arrow)
            write(stack,writers,files[1],q)
            if t in FRAMES:
                flags,log = stream.update(gated(new,q))
                before = next(previous).to_pandas()
                for k in PATTERNS:
                    counts = metrics.patterns.setdefault("chart_"+k,[0,0])
                    counts[0] += int(before[k].sum())
                    counts[1] += int(flags[k].sum())
                if log:
                    events.write_table(pa.Table.from_pylist(log,schema=EVENT))
                write(stack,writers,files[2],pd.concat([q[["open_time","close_time"]],flags],axis=1))
    check_feed(s,t,files)
    return metrics.finish()


def contexts(s):
    feeds = {}
    for t in HIGHER:
        f = pd.read_parquet(feature(s,t),columns=SOURCE)
        q = pd.read_parquet(audit(s,t),columns=["valid"])
        feeds[t] = Feed(s,t,gated(f,q))
    return feeds


def build_mtf(s,files,cutoff):
    from collectors.verify_features_v2 import check_mtf
    stream = MTFStream(s,contexts(s),as_of_ms=cutoff)
    totals = Metrics(s)
    writers = {}
    with ExitStack() as stack:
        it = [stack.enter_context(pq.ParquetFile(p)).iter_batches(BATCH)
              for p in [feature(s,"15m"),audit(s,"15m"),chart(s,"15m")]]
        for base,q,flags in zip(*it,strict=True):
            f = base.to_pandas()
            enriched,log = stream.update(Feed(s,"15m",gated(f,q.to_pandas())))
            enriched["volume"] = f.volume
            totals.add(enriched,log)
            research = pd.concat([enriched,flags.to_pandas().iloc[:,2:]],axis=1)
            for p,frame in zip(files,(enriched,research,log)):
                write(stack,writers,p,frame)
    check_mtf(s,files,cutoff)
    old = pd.read_csv(REPORTS/"mtf_statistics.csv").set_index("symbol").loc[s].to_dict()
    return {NAMES[-1]:[dict(totals.finish(),timeframe="15m",**{"old_"+k:v for k,v in old.items()})]}


def run(pilot=None,policy="continuity",export=False):
    started = time.perf_counter()
    cutoff = time.time_ns()//1000000
    config = version(policy)
    symbols = [pilot] if pilot else PAIRS
    free = shutil.disk_usage(DATA).free
    budget = sum(source_path(s,t).stat().st_size for s in symbols for t in CANDLE_LIMITS)*2+3*2**30
    if export:
        budget += 7*2**30
    print("Free / estimate",free,budget,flush=True)
    if free<budget:
        raise OSError("Insufficient free disk")
    reports = {k:[] for k in NAMES}
    def collect(result):
        for k,rows in result.items():
            reports[k].extend(rows)
    for s in symbols:
        lower = minutes(s,cutoff,policy)
        for t in (FRAMES if pilot else CANDLE_LIMITS):
            inputs = [source_path(s,t)]
            if t!="1m":
                inputs.append(source_path(s,"1m"))
            if t in FRAMES:
                from collectors.chart_features import outputs
                inputs.append(outputs(s,t)[0])
            collect(checkpoint(s+"_"+feature(s,t).stem,paths(s,t),inputs,config,
                    lambda files:build_feed(s,t,files,cutoff,policy,None if t=="1m" else lower)))
            print(s,t,round(time.perf_counter()-started,1),peak_mb(),flush=True)
        inputs = [p for t in FRAMES for p in paths(s,t)[:2]]+[chart(s,"15m"),REPORTS/"mtf_statistics.csv"]
        collect(checkpoint(s+"_mtf",downstream(s),inputs,config,lambda files:build_mtf(s,files,cutoff)))
        if export:
            p = downstream(s)[1]
            temp = p.with_suffix(".csv.partial")
            with pq.ParquetFile(p) as src,csv.CSVWriter(str(temp),src.schema_arrow) as writer:
                for batch in src.iter_batches(BATCH):
                    writer.write_batch(batch)
            temp.replace(p.with_suffix(".csv"))
        print(s,reports[NAMES[-1]][-1]["full_timeframe_coverage"],"complete",flush=True)
    pending = []
    for name,rows in reports.items():
        p = REPORTS/(name+("_"+pilot if pilot else "")+".csv")
        tmp = p.with_suffix(".partial")
        pd.DataFrame(rows).to_csv(tmp,index=False)
        pending.append((tmp,p,p.stat() if p.exists() else None))
    commit(pending)
    print("Elapsed",time.perf_counter()-started,"peak MiB",peak_mb())


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",choices=PAIRS)
    parser.add_argument("--policy",choices=["continuity","strict"],default="continuity")
    parser.add_argument("--csv",action="store_true")
    args = parser.parse_args()
    run(args.pilot,args.policy,args.csv)




