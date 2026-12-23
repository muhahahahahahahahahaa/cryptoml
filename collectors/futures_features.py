"""One USD-M contract at a time. Spot reads occur only for comparison and schema checks."""
from contextlib import ExitStack
from pathlib import Path
import time
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.csv as csv

from analysis.data_quality import RAW,Pipeline
from analysis.chart_patterns import ChartStream
from analysis.multi_timeframe import MTFStream,Feed,HIGHER,SOURCE
from analysis.advanced_volume import minute_index
from analysis.futures_features import (FuturesVolume,Config,attach,funding,EnrichmentStream,
                                       FIELDS,METRICS,BAR)
from collectors.futures_config import ROOT,REPORTS,load,digest
from collectors.rebuild_features_v2 import feature,audit,version
from collectors.volume_features import destinations as spot_volume
from collectors.sr_features import peak_mb

BASE = ROOT/"v2"
TFS = ("15m",*HIGHER)
CFG = Config()
SIZE = 32768
KEYS = ["open_time","close_time"]


def paths(s,export=False):
    files = {k+t:BASE/k/s/(t+".parquet") for k in ("features","quality") for t in TFS}
    files.update({k:BASE/k/s/"15m.parquet" for k in ("mtf","chart_patterns","volume","research",
                 "research_enriched","alignment")})
    files["eligible"] = BASE/"quality"/s/"eligibility.parquet"
    if export:
        files["csv"] = files["research_enriched"].with_suffix(".csv")
    return files


def sources(symbol,kind):
    return sorted((ROOT/"processed"/kind/symbol).glob("*/*.parquet"))


def read(symbol,kind,cols):
    files = sources(symbol,kind)
    if not files:
        return pd.DataFrame(columns=cols)
    return pq.read_table(files,columns=cols).to_pandas(ignore_metadata=True)


def minute_data(s):
    f = read(s,"klines",KEYS+["high","low","volume","available_time","segment"])
    if f.empty or not (f.available_time==f.close_time+1).all():
        raise ValueError("Unverified minute availability")
    q = f[KEYS+["segment"]].assign(valid=True,incomplete=False)
    return minute_index(f,q),f.open_time.to_numpy().copy()


def spot_source(spot):
    manifest = load(feature(spot,"15m").parents[2]/"checkpoints"/(spot+"_15m.json"))
    files = feature(spot,"15m"),audit(spot,"15m")
    if (manifest["signature"]["config"]!=version("continuity") or
            manifest["hashes"][:2]!=[digest(p) for p in files]):
        raise ValueError("Unverified Spot reference")
    f = pd.read_parquet(files[0],columns=KEYS+["close","volume","quote_asset_volume","volume_delta"])
    q = pd.read_parquet(files[1],columns=KEYS+["valid","segment"])
    if not f[KEYS].equals(q[KEYS]):
        raise ValueError("Spot reference misaligned")
    f = f.assign(event_time=f.close_time,available_time=f.close_time+1,segment=q.segment)
    f = f[q.valid].copy()
    f["spot_cvd"] = f.groupby("segment").volume_delta.cumsum()
    return f


def aligned(meta,base,cfg):
    s = meta["futures_symbol"]
    d = base.close_time.to_numpy()+1
    a = dict(decision_ms=d,native_close=base.close.to_numpy(),native_volume=base.volume.to_numpy(),
             segment=base.segment.to_numpy(),quote=base.quote_asset_volume.to_numpy(),
             delta=base.volume_delta.to_numpy(),multiplier=np.full(len(d),meta["contract_multiplier"]))
    fields = ["event_time","available_time","segment"]
    src = read(s,"metrics",fields+list(METRICS.values()))
    attach(a,src,"metrics",METRICS,300000,300000)
    del src
    for k,kind in (("mark","mark_price"),("index","index_price"),("premium","premium_index")):
        src = read(s,kind,fields+["close"])
        # Retain provider segment boundaries even if missing minutes fall between decisions.
        src = src.loc[(src.event_time+1)%BAR==0].reset_index(drop=True)
        attach(a,src,k,{k:"close"},BAR,1)
        del src
    spot = spot_source(meta["spot_symbol"])
    attach(a,spot,"spot",dict(spot_close="close",spot_quote="quote_asset_volume",spot_volume="volume",
           spot_delta="volume_delta",spot_cvd="spot_cvd"),BAR,1)
    events = read(s,"funding",fields+["funding_rate","funding_interval_hours"])
    a.update(funding(d,events,cfg))
    return a


def emit(writers,stack,files,key,f):
    tab = pa.Table.from_pandas(f,preserve_index=False)
    if key not in writers:
        writers[key] = stack.enter_context(pq.ParquetWriter(files[key],tab.schema,compression="zstd",use_dictionary=False))
    writers[key].write_table(tab)
    if key=="research_enriched" and "csv" in files:
        if "csv" not in writers:
            writers["csv"] = stack.enter_context(csv.CSVWriter(str(files["csv"]),tab.schema))
        writers["csv"].write_table(tab)


def feed(s,tf,files,opens,cutoff):
    raw = read(s,"klines_"+tf,RAW+["complete","observed","available_time"])
    if raw.empty or not raw.open_time.is_monotonic_increasing or raw.open_time.duplicated().any():
        raise ValueError("Invalid aggregate feed")
    pipe = Pipeline(s,tf,cutoff,market="usdm",minutes=opens)
    with ExitStack() as stack:
        writers = {}
        for i in range(0,len(raw),SIZE):
            f = raw.iloc[i:i+SIZE].reset_index(drop=True)
            valid = f.complete & (f.available_time==f.close_time+1) & (f.open_time>=0)
            if not valid.equals(f.complete):
                raise ValueError("Aggregate not available at close")
            new,q = pipe.update(f)
            if not np.array_equal(q.valid,f.complete):
                raise ValueError(f"V2 eligibility changed {s} {tf} {int((q.valid!=f.complete).sum())}")
            q["observed"] = f.observed
            emit(writers,stack,files,"quality"+tf,q)
            new = new[q.valid].copy()
            if len(new):
                if (new.number_of_trades%1!=0).any():
                    raise ValueError("Invalid trade count")
                new["number_of_trades"] = new.number_of_trades.astype("int64")
                emit(writers,stack,files,"features"+tf,new)


def context(s,files):
    return {t:Feed(s,t,pd.read_parquet(files["features"+t],columns=SOURCE),"usdm") for t in HIGHER}


def eligibility(a,x):
    ids = a["segment"]
    tech = ids>0
    oi = np.isfinite(a["oi"])
    funding_ok = np.isfinite(a["funding_rate"])
    full = np.isfinite(x[list(FIELDS)]).all(axis=1).to_numpy()
    return pd.DataFrame(dict(decision_ms=a["decision_ms"],technical=tech,funding_enabled=tech&funding_ok,
                             oi_enabled=tech&oi,full_cross_market=tech&full))


def build(meta,files,cfg=CFG):
    start = time.perf_counter()
    s = meta["futures_symbol"]
    minute,opens = minute_data(s)
    cutoff = int(minute[0,-1]+1)
    for tf in TFS:
        feed(s,tf,files,opens,cutoff)
    del opens
    q = pd.read_parquet(files["quality15m"],columns=KEYS+["valid","incomplete","segment"])
    q = q.loc[q.valid].reset_index(drop=True)
    base = pd.read_parquet(files["features15m"],columns=KEYS+["close","volume","volume_delta","quote_asset_volume"])
    if not base[KEYS].equals(q[KEYS]) or base.open_time.min()<meta["onboard_date"]:
        raise ValueError("Base eligibility or listing mismatch")
    a = aligned(meta,base.assign(segment=q.segment),cfg)
    stream = MTFStream(s,context(s,files),market="usdm",as_of_ms=cutoff)
    chart = ChartStream(s,"15m",market="usdm",as_of_ms=cutoff)
    vol = FuturesVolume()
    enrich = EnrichmentStream(cfg)
    max_error = 0.
    with ExitStack() as stack:
        src = stack.enter_context(pq.ParquetFile(files["features15m"]))
        writers = {}
        pos = 0
        for batch in src.iter_batches(SIZE):
            f = batch.to_pandas()
            part = slice(pos,pos+len(f))
            quality = q.iloc[part].reset_index(drop=True)
            inputs = {k:v[part] for k,v in a.items()}
            mtf,log = stream.update(Feed(s,"15m",f,"usdm"))
            patterns,_ = chart.update(f)
            volume,errors = vol.update(f,quality,minute)
            if np.isfinite(errors[:,1]).any():
                max_error = max(max_error,float(np.nanmax(errors[:,1])))
            native = pd.concat([mtf,patterns,volume],axis=1)
            extra = enrich.update(inputs)
            log = pd.concat([log,pd.DataFrame({k:v for k,v in inputs.items() if k!="decision_ms"})],axis=1)
            for key,data in (("mtf",mtf),("chart_patterns",pd.concat([f[KEYS],patterns],axis=1)),
                             ("volume",pd.concat([f[KEYS],volume],axis=1)),("research",native),
                             ("research_enriched",pd.concat([native,extra],axis=1)),
                             ("alignment",log),("eligible",eligibility(inputs,extra))):
                emit(writers,stack,files,key,data)
            pos += len(f)
    if pos!=len(q):
        raise ValueError("Incomplete build")
    return dict(rows=pos,seconds=time.perf_counter()-start,peak_mib=peak_mb(),max_profile_relative_error=max_error)

