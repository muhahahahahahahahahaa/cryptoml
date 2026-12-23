"""Re-runnable dataset checkpoints. Publish only after the complete batch verifies."""
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import shutil
import time

import pandas as pd
import pyarrow.parquet as pq

from analysis.support_resistance import VERSION, SRStream
from collectors.pattern_audit import KEYS, REPORTS, audit, target
from collectors.sr_features import (AUDIT, CONFIGS, EVENT_SCHEMA, QUALITY, STATS, Metrics,
                                    stage, temporary)
from collectors.structure_features import commit
from collectors.verify_sr import audit_inputs, check_reports

JOURNAL = REPORTS / ".sr-progress.json"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def checkpoint(key, sources, entry):
    stream = SRStream(*key,CONFIGS)
    signature = [VERSION,stream.config_hash,*key,
                 *[[p.stat().st_size,p.stat().st_mtime_ns] for p in sources]]
    if entry.get("signature")==signature:
        paths = [base.with_name(name) for base,name in zip((*sources,AUDIT),entry["files"],strict=True)]
        if all(p.name.endswith(".sr.tmp") and p.is_file() and not p.is_symlink() and
               digest(p)==sha for p,sha in zip(paths,entry["sha"],strict=True)):
            return signature,paths
    return signature,None


def run(pilot=False):
    start = time.perf_counter()
    keys = [("BTCUSDT","15m")] if pilot else KEYS
    REPORTS.mkdir(exist_ok=True)
    free = shutil.disk_usage(REPORTS).free
    size = sum(target(*k,".parquet").stat().st_size for k in keys)
    budget = 3*size + 2**30
    print("Free bytes",free,"budget",budget,flush=True)
    journal = {} if pilot or not JOURNAL.exists() else json.loads(JOURNAL.read_text())
    if free < budget - sum(target(*k,".parquet").stat().st_size for k in keys if "/".join(k) in journal):
        raise OSError("Insufficient disk space for staged migration")
    audit()
    cutoff = time.time_ns()//1000000
    expected = audit_inputs(keys,cutoff)
    records,quality,logs,pending = [],[],[],[]
    with ExitStack() as cleanup:
        for key in keys:
            pair, code = key
            token = "/".join(key)
            sources = [target(*key,ext) for ext in (".csv",".parquet")]
            stamps = [p.stat() for p in sources]
            entry = journal.get(token,{})
            signature,paths = checkpoint(key,sources,entry)
            if paths is None:
                m = Metrics(*key)
                with ExitStack() as local:
                    paths = []
                    for source in sources:
                        if source.suffix==".csv":
                            path = stage(source,source,m,cutoff)
                        else:
                            log = temporary(AUDIT)
                            local.callback(log.unlink,missing_ok=True)
                            with pq.ParquetWriter(log,EVENT_SCHEMA,compression="zstd") as writer:
                                path = stage(source,source,m,cutoff,writer)
                        paths.append(path)
                        local.callback(path.unlink,missing_ok=True)
                    paths.append(log)
                    stats,q = m.finish()
                    if q!=expected.iloc[len(records)].to_dict():
                        raise ValueError("Input quality mismatch "+token)
                    entry = dict(signature=signature,files=[p.name for p in paths],
                                 sha=[digest(p) for p in paths],stats=stats,quality=q)
                    if not pilot:
                        journal[token] = entry
                        tmp = JOURNAL.with_suffix(".tmp")
                        tmp.write_text(json.dumps(journal,allow_nan=False))
                        tmp.replace(JOURNAL)
                    local.pop_all()
            if pilot:
                for p in paths:
                    cleanup.callback(p.unlink,missing_ok=True)
            pending.extend(zip(paths[:2],sources,stamps))
            logs.append(paths[2])
            records.append(entry["stats"])
            quality.append(entry["quality"])
            print(token,len(records),entry["stats"]["total_candles"],round(time.perf_counter()-start,2),flush=True)
        pd.testing.assert_frame_equal(expected,pd.DataFrame(quality))
        report_paths = []
        for dest in (STATS,QUALITY,AUDIT):
            tmp = temporary(dest)
            cleanup.callback(tmp.unlink,missing_ok=True)
            pending.append((tmp,dest,dest.stat() if dest.exists() else None))
            report_paths.append(tmp)
        stats_path,quality_path,event_path = report_paths
        pd.DataFrame(records).to_csv(stats_path,index=False)
        expected.to_csv(quality_path,index=False)
        with pq.ParquetWriter(event_path,EVENT_SCHEMA,compression="zstd") as writer:
            for path in logs:
                with pq.ParquetFile(path) as f:
                    for batch in f.iter_batches(100000):
                        writer.write_batch(batch)
        check_reports(*report_paths,keys)
        if pilot:
            print(records[0])
            print("Pilot staged bytes",sum(p.stat().st_size for p,_,_ in pending))
        else:
            commit(pending)
            JOURNAL.unlink(missing_ok=True)
            for log in logs:
                log.unlink(missing_ok=True)
    print("Elapsed seconds",round(time.perf_counter()-start,2))


if __name__=="__main__":
    run()

