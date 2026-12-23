"""Checkpoint by symbol and publish a verified batch on one local volume."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import os
import time

import pandas as pd
import pyarrow.parquet as pq

from analysis.multi_timeframe import VERSION, FRAMES
from collectors.historical import PAIRS, CANDLE_LIMITS
from collectors.mtf_features import (ROOT, REPORTS, CONFIG, AUDIT, STATS, ZERO, QUALITY,
                                     HIGHER, generate, source_path, zero_ranges)
from collectors.structure_features import commit
from collectors.verify_mtf import verify_symbol

JOURNAL = REPORTS/".mtf-progress.json"


def manifest_path():
    return ROOT/"spot"/"manifest.json"


def destinations(symbol):
    if symbol not in PAIRS:
        raise ValueError(symbol)
    return [ROOT/"spot"/symbol/("15m"+ext) for ext in (".parquet",".csv")]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def dependencies(symbol,config):
    return dict(version=VERSION,market="spot",venue="binance",symbol=symbol,
                config=hashlib.sha256(json.dumps(asdict(config),sort_keys=True).encode()).hexdigest(),
                inputs={tf:digest(source_path(symbol,tf)) for tf in FRAMES})


def temporary(path):
    path.parent.mkdir(exist_ok=True,parents=True)
    fd,name = tempfile.mkstemp(dir=path.parent,suffix=".mtf.tmp")
    os.close(fd)
    return Path(name)


def cached(entry,signature,parents):
    if entry.get("signature")!=signature:
        return None
    try:
        files = [p.with_name(n) for p,n in zip(parents,entry["names"],strict=True)]
        if all(p.name.endswith(".mtf.tmp") and p.is_file() and not p.is_symlink()
               and digest(p)==d for p,d in zip(files,entry["digests"],strict=True)):
            return files
    except (ValueError,KeyError,OSError,TypeError):
        pass
    return None


def check(metrics,verified):
    if any(metrics[k]!=v for k,v in verified.items()):
        raise ValueError("Statistics mismatch")


def stage_symbol(symbol,signature,cutoff,journal,pilot):
    parents = [*destinations(symbol),AUDIT]
    entry = journal.get(symbol,{})
    paths = cached(entry,signature,parents)
    if paths:
        check(entry["stats"],verify_symbol(symbol,paths,entry["cutoff"]))
        return paths,entry
    with ExitStack() as cleanup:
        paths = []
        for dest in parents:
            tmp = temporary(dest)
            paths.append(tmp)
            cleanup.callback(tmp.unlink,missing_ok=True)
        stats = generate(symbol,paths,cutoff)
        check(stats,verify_symbol(symbol,paths,cutoff))
        entry = dict(signature=signature,cutoff=cutoff,stats=stats,names=[p.name for p in paths],
                     digests=[digest(p) for p in paths])
        if not pilot:
            journal[symbol] = entry
            tmp = temporary(JOURNAL)
            cleanup.callback(tmp.unlink,missing_ok=True)
            tmp.write_text(json.dumps(journal,allow_nan=False))
            tmp.replace(JOURNAL)
        cleanup.pop_all()
        return paths,entry


def run(pilot=False):
    start = time.perf_counter()
    REPORTS.mkdir(exist_ok=True)
    symbols = PAIRS[:1] if pilot else PAIRS
    if pilot:
        symbols = ["BTCUSDT"]
    estimate = sum(source_path(s,"15m").stat().st_size for s in symbols)*9+2**30
    free = shutil.disk_usage(REPORTS).free
    print("Free bytes",free,"budget",estimate,flush=True)
    if free<estimate:
        raise OSError("Not enough disk space")
    cutoff = time.time_ns()//1000000
    journal = {} if pilot or not JOURNAL.exists() else json.loads(JOURNAL.read_text())
    pending,logs,records,zeros,manifest = [],[],[],[],{}
    with ExitStack() as cleanup:
        for symbol in symbols:
            signature = dependencies(symbol,CONFIG)
            dests = destinations(symbol)
            old = [p.stat() if p.exists() else None for p in dests]
            paths,entry = stage_symbol(symbol,signature,cutoff,journal,pilot)
            if pilot:
                for p in paths:
                    cleanup.callback(p.unlink,missing_ok=True)
                print(entry["stats"])
                print("Staged bytes",sum(p.stat().st_size for p in paths))
                print("Pilot seconds",round(time.perf_counter()-start,2))
                return
            pending.extend(zip(paths[:2],dests,old))
            manifest[symbol] = dict(signature=signature,cutoff=entry["cutoff"],digests=entry["digests"][:2])
            records.append(entry["stats"])
            logs.append(paths[2])
            zeros.append(zero_ranges(symbol,cutoff))
            print(symbol,"verified",round(time.perf_counter()-start,2),flush=True)
        for dest in (STATS,QUALITY,ZERO,AUDIT,manifest_path()):
            tmp = temporary(dest)
            cleanup.callback(tmp.unlink,missing_ok=True)
            pending.append((tmp,dest,dest.stat() if dest.exists() else None))
        stats,quality,zero,audit,version = [t[0] for t in pending[-5:]]
        table = pd.DataFrame(records)
        table.to_csv(stats,index=False)
        qc = table[["symbol","total_15m_candles","valid_base_candles","valid_aligned_candles",
                    *["missing_"+tf for tf in HIGHER],"full_timeframe_coverage",
                    "future_timestamp_violations","stale_timestamp_violations"]].copy()
        qc["invalid_base_candles"] = qc.total_15m_candles-qc.valid_base_candles
        qc.to_csv(quality,index=False)
        all_years = pd.concat(zeros,ignore_index=True)
        all_years.to_csv(zero,index=False)
        if all_years.groupby(["symbol","timeframe"]).ngroups != len(symbols)*len(CANDLE_LIMITS):
            raise ValueError("Missing quality groups")
        print("Quality",all_years.sum(numeric_only=True).to_dict(),flush=True)
        with pq.ParquetWriter(audit,pq.read_schema(logs[0]),compression="zstd") as writer:
            for path in logs:
                with pq.ParquetFile(path) as src:
                    for batch in src.iter_batches(65536):
                        writer.write_batch(batch)
        if pq.read_metadata(audit).num_rows!=table.total_15m_candles.sum():
            raise ValueError("Audit length mismatch")
        version.write_text(json.dumps(manifest,indent=2))
        for symbol in symbols:
            if dependencies(symbol,CONFIG)!=manifest[symbol]["signature"]:
                raise RuntimeError("Source changed during processing: "+symbol)
        commit(pending)
        JOURNAL.unlink(missing_ok=True)
        for path in logs:
            path.unlink(missing_ok=True)
    print("Seconds",round(time.perf_counter()-start,2))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",action="store_true")
    run(parser.parse_args().pilot)

