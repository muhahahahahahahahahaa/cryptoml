"""One feed per atomic checkpoint. Only verified V2 continuity inputs."""
from dataclasses import asdict,replace
from pathlib import Path
import argparse
import json
import shutil
import time

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from collectors.volume_features import (build,minutes,destinations,CONFIG,ROOT,REPORTS,PAIRS,
                                         FRAMES,NAMES,peak_mb)
from collectors.verify_volume import verified,replay,verify,feature,digest
from collectors.structure_features import commit


def journal(s,t):
    return ROOT/"volume"/"checkpoints"/(s+"_"+t+".json")


def signature(s,t,cfg,minute,feed):
    return dict(symbol=s,timeframe=t,market="spot",venue="binance",config=asdict(cfg),schema=1,
                inputs=minute+feed,rows=pq.read_metadata(feature(s,t)).num_rows,
                code=[digest(Path(p)) for p in ("analysis/advanced_volume.py","collectors/volume_features.py",
                      "collectors/verify_volume.py","collectors/resume_volume.py")])


def reusable(entry,sig,files):
    return (entry.get("signature")==sig and entry.get("rows")==sig["rows"]
            and all(p.is_file() and not p.is_symlink() for p in files)
            and entry.get("hashes")==[digest(p) for p in files]
            and pq.read_metadata(files[0]).num_rows==sig["rows"])


def pending(paths):
    for p in paths:
        p.parent.mkdir(parents=True,exist_ok=True)
    return [(p.with_suffix(p.suffix+".partial"),p,p.stat() if p.exists() else None) for p in paths]


def checkpoint(s,t,source,hashes,cfg,export):
    files = destinations(s,t,export)
    js = journal(s,t)
    sig = signature(s,t,cfg,hashes,verified(s,t))
    entry = json.loads(js.read_text()) if js.exists() else {}
    if reusable(entry,sig,files):
        return entry["reports"]
    pairs = pending(files+[js])
    staged = [p[0] for p in pairs[:-1]]
    result = build(s,t,source,staged,cfg)
    rows = replay(s,t,source,staged,cfg)
    if rows!=sig["rows"] or sig!=signature(s,t,cfg,hashes,verified(s,t)):
        raise ValueError("Changed source or incomplete replay")
    entry = dict(signature=sig,rows=rows,export=export,reports=result,hashes=[digest(p) for p in staged])
    pairs[-1][0].write_text(json.dumps(entry,allow_nan=False,default=lambda x:x.item()))
    commit(pairs)
    return result


def run(pilot=None,cfg=CONFIG,export=False):
    start = time.perf_counter()
    free = shutil.disk_usage(ROOT).free
    budget = (12 if export else 5)*2**30
    print("Free / budget",free,budget,flush=True)
    if free<budget:
        raise OSError("Insufficient disk")
    records = []
    for s in ([pilot] if pilot else PAIRS):
        hashes = verified(s,"1m")
        source = minutes(s)
        for t in (["15m"] if pilot else FRAMES):
            record = checkpoint(s,t,source,hashes,cfg,export)
            records.append(record)
            print(s,t,"seconds",round(time.perf_counter()-start,1),"MiB",peak_mb(),
                  "profile",record[NAMES[2]][0],flush=True)
        del source
        if verified(s,"1m")!=hashes:
            raise ValueError("Changed minute feed")
    suffix = "_"+pilot if pilot else ""
    pairs = pending([REPORTS/(n+suffix+".csv") for n in NAMES]+[REPORTS/("volume_examples"+suffix+".html")])
    for name,(temp,_,_) in zip(NAMES,pairs):
        pd.DataFrame([row for item in records for row in item[name]]).to_csv(temp,index=False)
    from collectors.volume_html import render
    render(pairs[-1][0],[r["example"] for r in records if r["example"]])
    commit(pairs)
    if not pilot:
        verify(cfg)
    print("Total seconds",round(time.perf_counter()-start,2),"peak MiB",peak_mb())


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",choices=PAIRS)
    parser.add_argument("--research-version",choices=["v2"],default="v2")
    parser.add_argument("--csv",action="store_true")
    args = parser.parse_args()
    run(args.pilot,replace(CONFIG,research_version=args.research_version),args.csv)

