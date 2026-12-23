"""Verify source lineage, column preservation, decision clocks and split-independent replay."""
from dataclasses import asdict
from contextlib import ExitStack
import json
import hashlib
from pathlib import Path
import pandas as pd
import numpy as np
import pyarrow.parquet as pq
from analysis.futures_features import FIELDS,calculate,METRICS,BAR,HOUR
from analysis.data_quality import RAW
from analysis.candlestick import STEPS
from collectors.futures_features import (BASE,TFS,ROOT,CFG,load,digest,sources,paths,feature,audit,read,
                                        spot_volume,eligibility)
from collectors.verify_mtf import CSVRows


def metadata():
    all_meta = load(ROOT/"metadata"/"contracts.json")
    if len({m["futures_symbol"] for m in all_meta})!=7:
        raise ValueError("Expected seven contracts")
    for m in all_meta:
        spot = m["spot_symbol"]
        mult = 1000 if spot=="SHIBUSDT" else 1
        expected = "1000SHIBUSDT" if mult==1000 else spot
        if (m["market"]!="usdm" or m["contract_type"]!="PERPETUAL" or m["futures_symbol"]!=expected
                or m["contract_multiplier"]!=mult or m["base_asset"]+"USDT"!=expected
                or m["quote_asset"]!="USDT" or m["margin_asset"]!="USDT"):
            raise ValueError("Unverified contract identity")
    return all_meta


def signature(meta,cfg=CFG,check=True):
    s = meta["futures_symbol"]
    manifest = ROOT/"manifests"/(s+"-processed.json")
    info = load(manifest)
    if check:
        for kind in ["klines","metrics","funding","mark_price","index_price","premium_index",
                     *["klines_"+t for t in TFS]]:
            files = sources(s,kind)
            expected = {p for p in info if p.startswith("processed/"+kind+"/"+s+"/")}
            if {p.relative_to(ROOT).as_posix() for p in files}!=expected:
                raise ValueError("Partition inventory mismatch "+kind)
            for p in files:
                if digest(p)!=info[p.relative_to(ROOT).as_posix()]["sha256"]:
                    raise ValueError("Source changed "+str(p))
    spot = meta["spot_symbol"]
    code = ["analysis/"+n+".py" for n in ("futures_features","data_quality","market_structure",
             "candlestick","multi_timeframe","support_resistance","chart_patterns","advanced_volume")]
    code += ["collectors/"+n+".py" for n in ("futures_features","verify_futures_features")]
    return dict(version=1,symbol=s,config=asdict(cfg),contract=meta,manifest=digest(manifest),
                spot=[digest(p) for p in (feature(spot,"15m"),audit(spot,"15m"))],
                code=[digest(Path(p)) for p in code])


def clocks(log,cfg=CFG):
    d = log.decision_ms
    for k in ("metrics","mark","index","premium","spot","funding"):
        t,a = log[k+"_event_ms"],log[k+"_available_ms"]
        valid = t>=0
        if ((a>=0)!=valid).any() or (valid&((a<t)|(a>d))).any():
            raise ValueError("Future or impossible source time "+k)
        lag = 300000 if k=="metrics" else 1
        if k=="funding":
            if (valid & (d-t>cfg.funding_max_hours*HOUR)).any():
                raise ValueError("Stale funding")
        elif (valid&(t!=d-lag)).any():
            raise ValueError("Stale "+k)
    for t in TFS[1:]:
        end = log["tf"+t+"_end_ms"]
        available = log["tf"+t+"_available_ms"]
        if ((end!=d//STEPS[t]*STEPS[t])|(available>d)|(end>available)).any():
            raise ValueError("Stale or future MTF")


def verify_one(meta,files,cfg=CFG):
    s,spot = meta["futures_symbol"],meta["spot_symbol"]
    schema = pq.read_schema(spot_volume(spot,"15m")[1])
    if (len(schema)!=266 or not pq.read_schema(files["research"]).equals(schema)
            or pq.read_schema(files["research_enriched"]).names!=schema.names+list(FIELDS)):
        raise ValueError("Research schema mismatch")
    for t in TFS:
        source = read(s,"klines_"+t,RAW+["complete"])
        actual = pd.read_parquet(files["features"+t],columns=RAW)
        expected = source.loc[source.complete,RAW].reset_index(drop=True)
        pd.testing.assert_frame_equal(actual,expected,check_exact=True,check_dtype=False)
        if len(pq.read_schema(files["features"+t]))!=124:
            raise ValueError("Source schema")
    n = 0
    with ExitStack() as stack:
        feeds = [stack.enter_context(pq.ParquetFile(files[k])).iter_batches(40961)
                 for k in ("features15m","mtf","chart_patterns","volume","research","research_enriched","alignment","eligible")]
        if "csv" in files:
            reader = CSVRows(files["csv"],pq.read_schema(files["research_enriched"]))
            stack.callback(reader.reader.close)
        for base,mtf,chart,vol,native,enriched,audit,mask in zip(*feeds,strict=True):
            if (not mtf.select(range(124)).equals(base) or not native.select(range(196)).equals(mtf)
                    or not native.select(range(196,226)).equals(chart.select(range(2,32)))
                    or not native.select(range(226,266)).equals(vol.select(range(2,42)))
                    or not enriched.select(range(266)).equals(native)):
                raise ValueError("Native data changed")
            log = audit.to_pandas()
            clocks(log,cfg)
            if not np.array_equal(log.decision_ms,base.column("close_time").to_numpy()+1):
                raise ValueError("Decision key mismatch")
            if not np.array_equal(log.native_close,base.column("close").to_numpy()):
                raise ValueError("Futures price mismatch")
            if not log.symbol.eq(s).all() or not log.market.eq("usdm").all():
                raise ValueError("Feed identity")
            if np.isinf(enriched.to_pandas().to_numpy(float,na_value=np.nan)).any():
                raise ValueError("Infinite values")
            if "csv" in files:
                reader.compare(enriched)
            n += len(base)
        if "csv" in files:
            reader.finish()
    # Entire-symbol reference for the incremental 50-column layer.
    a = pd.read_parquet(files["alignment"])
    inputs = {k:a[k].to_numpy() for k in a}
    expected = calculate(inputs,cfg)
    result = pd.read_parquet(files["research_enriched"],columns=list(FIELDS))
    pd.testing.assert_frame_equal(expected,result,check_exact=True)
    pd.testing.assert_frame_equal(eligibility(inputs,result),pd.read_parquet(files["eligible"]))
    if n!=len(result) or not result.long_short_imbalance.dropna().between(-1,1).all():
        raise ValueError("Rows or imbalance")
    return n


def journal(s):
    return BASE/"checkpoints"/(s+".json")


def reusable(entry,sig,files):
    return (entry.get("signature")==sig and entry.get("rows",0)>0 and
            all(p.is_file() and not p.is_symlink() for p in files.values()) and
            entry.get("outputs")=={k:digest(p) for k,p in files.items()} and
            pq.read_metadata(files["research_enriched"]).num_rows==entry["rows"])


def verify():
    total = 0
    for meta in metadata():
        s = meta["futures_symbol"]
        entry = load(journal(s))
        files = paths(s,entry["csv"])
        if not reusable(entry,signature(meta),files):
            raise ValueError("Stale "+s)
        total += verify_one(meta,files)
        print(s,"verified",flush=True)
    print("Verified",total,"316-column rows")


if __name__=="__main__":
    verify()

