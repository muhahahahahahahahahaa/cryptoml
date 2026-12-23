"""Single writer. Never modifies source feeds."""
import argparse
from dataclasses import asdict
import json
import shutil
import time
import pandas as pd
import pyarrow.parquet as pq
from pathlib import Path
from collectors.resume_futures_features import pending,commit
from collectors.verify_futures_features import metadata
from collectors.sr_features import peak_mb
from strategies.config import RULES
from .generate_labels import (CONFIGS,DATA,KEYS,load,digest,inputs,dataset,simulate,
                              partition,strategy_rows)
from .verify_labels import verify,checkpoint,reusable

def jobs():
    contracts = metadata()
    for m in ("spot","futures"):
        for item in contracts:
            yield m,item[m+"_symbol"]

def signature(m,s,d,hashes):
    code = sorted(p for folder in ("strategies","risk","labeling") for p in Path(folder).glob("*.py")
                  if p.name!="reports.py")
    return dict(version=1,venue="binance",market=m,symbol=s,direction=d,inputs=hashes,
                configs=[asdict(c) for c in CONFIGS],rules=RULES,code={str(p):digest(p) for p in code})

def write_partition(m,s,d,f,minute,events,sig):
    pairs = []
    outputs = {}
    def stage(kind,name,frame):
        dest = partition(kind,m,s,d,name)
        pair = pending([dest])[0]
        frame.to_parquet(pair[0],index=False,compression="zstd",row_group_size=32768)
        if pq.read_metadata(pair[0]).num_rows!=len(frame):
            raise ValueError("Truncated staged file")
        pairs.append(pair)
        outputs[dest.relative_to(DATA).as_posix()] = digest(pair[0])
    for c in CONFIGS:
        r = pd.concat([simulate(f.iloc[i:i+65536],minute,events,m,s,d,c)
                       for i in range(0,len(f),65536)],ignore_index=True)
        verify(r,d,c)
        stage("outcomes",c.name,r)
        stage("baseline",c.name,r[KEYS+["candidate_id","label","exit_time","exit_reason"]])
        stage("quality",c.name,r.loc[r.label.isna(),KEYS+["candidate_id","exit_reason","exit_time"]])
        if c.bars==16:
            rows = list(strategy_rows(f,r,m,s,d))
            if not rows:
                raise ValueError("No strategy events")
            a = pd.concat(rows,ignore_index=True)
            n = len(a)
            stage(m,"candidates",a)
            ref = r.iloc[a.outcome_row].reset_index(drop=True)
            if not a.decision_time.equals(ref.decision_time):
                raise ValueError("Strategy alignment")
            stage("strategies",c.name,pd.concat([a,ref[["label","exit_time","exit_reason"]]],axis=1))
            del a,ref,rows
        del r
    js = pending([checkpoint(m,s,d)])[0]
    result = dict(rows=len(f),strategies=n,bytes=sum(p.stat().st_size for p,_,_ in pairs))
    js[0].write_text(json.dumps(dict(signature=sig,outputs=outputs,**result)))
    commit(pairs+[js])
    print(m,s,d,result,"peak MiB",peak_mb(),flush=True)

def run(pilot=None):
    DATA.mkdir(parents=True,exist_ok=True)
    start = time.perf_counter()
    for m,s in jobs():
        if pilot and s!=pilot:
            continue
        t = time.perf_counter()
        free = shutil.disk_usage(DATA).free
        print(m,s,"free GiB",round(free/2**30,2),flush=True)
        if free<3*2**30:
            raise OSError("Insufficient staging space")
        path,hashes = inputs(m,s)
        source = None
        for d in ([1] if m=="spot" else [1,-1]):
            sig = signature(m,s,d,hashes)
            js = checkpoint(m,s,d)
            if js.exists() and reusable(load(js),sig):
                print("Verified checkpoint",s,d,flush=True)
                continue
            if source is None:
                source = dataset(m,s,path)
            write_partition(m,s,d,*source,sig)
        del source
        print("Seconds",round(time.perf_counter()-t,2),flush=True)
    print("Elapsed",time.perf_counter()-start)

if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",choices=sorted({s for _,s in jobs()}))
    run(parser.parse_args().pilot)
