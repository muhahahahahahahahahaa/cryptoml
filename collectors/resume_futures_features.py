"""Build verified, isolated USD-M research products. No network access."""
from dataclasses import asdict
import argparse
import json
import shutil
import time

from collectors.futures_features import (BASE,REPORTS,CFG,paths,build,load,digest,peak_mb)
from collectors.verify_futures_features import metadata,signature,journal,reusable,verify_one
from collectors.structure_features import commit


def pending(paths):
    pairs = []
    for dest in paths:
        dest.parent.mkdir(parents=True,exist_ok=True)
        pairs.append((dest.with_suffix(dest.suffix+".partial"),dest,dest.stat() if dest.exists() else None))
    return pairs


def process(meta,export,cfg=CFG):
    start = time.perf_counter()
    s = meta["futures_symbol"]
    files = paths(s,export)
    sig = signature(meta,cfg)
    js = journal(s)
    if js.exists():
        entry = load(js)
        if reusable(entry,sig,files):
            print(s,"verified checkpoint",entry["rows"],flush=True)
            return files
    pairs = pending([*files.values(),js])
    staged = dict(zip(files,[r[0] for r in pairs[:-1]]))
    metrics = build(meta,staged,cfg)
    n = verify_one(meta,staged,cfg)
    if n!=metrics["rows"] or sig!=signature(meta,cfg,False):
        raise ValueError("Changed sources or incomplete replay")
    metrics.update(elapsed=time.perf_counter()-start,peak_mib=peak_mb(),
                   size_bytes=sum(p.stat().st_size for p in staged.values()))
    pairs[-1][0].write_text(json.dumps(dict(**metrics,signature=sig,csv=export,
                              outputs={k:digest(p) for k,p in staged.items()}),allow_nan=False))
    commit(pairs)
    print(s,metrics,flush=True)
    return files


def run(pilot=None,export=False):
    start = time.perf_counter()
    BASE.mkdir(parents=True,exist_ok=True)
    free = shutil.disk_usage(BASE).free
    budget = (3 if pilot else 12)*2**30+(7*2**30 if export else 0)
    print("Free / budget",free,budget,flush=True)
    if free<budget:
        raise OSError("Insufficient disk")
    selected = [m for m in metadata() if pilot is None or pilot==m["futures_symbol"]]
    if not selected:
        raise ValueError("Unknown contract")
    products = [(m,process(m,export)) for m in selected]
    if not pilot:
        from collectors.futures_feature_reports import generate
        generate(products)
    print("Elapsed",time.perf_counter()-start,"peak MiB",peak_mb())


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot")
    parser.add_argument("--csv",action="store_true")
    args = parser.parse_args()
    run(args.pilot,args.csv)

