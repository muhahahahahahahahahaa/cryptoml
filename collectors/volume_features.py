"""Volume datasets and per-feed diagnostics, separate from the V2 build."""
from contextlib import ExitStack
from pathlib import Path
import time
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pyarrow.csv as csv

from analysis.advanced_volume import (VolumeStream,VolumeConfig,COLUMNS,FIELDS,BINARY,minute_index,allocate)
from collectors.rebuild_features_v2 import (ROOT,feature,audit,downstream,FRAMES,PAIRS,REPORTS,peak_mb)

CONFIG = VolumeConfig()
Q = ["open_time","close_time","segment","valid","incomplete"]
KEYS = Q[:2]
BATCH = 32768
NAMES = ("volume_statistics","volume_data_quality","volume_profile_audit",
         "volume_feature_coverage","volume_feature_redundancy")
EVENTS = [COLUMNS[i] for i in (18,19,25,26,32,33,34,35,39)]


def destinations(s,t,export=False):
    files = [ROOT/"volume"/"spot"/s/(t+".parquet")]
    if t=="15m":
        files.append(ROOT/"research_volume"/"spot"/s/"15m.parquet")
        if export:
            files.append(files[-1].with_suffix(".csv"))
    return files


def minutes(s):
    return minute_index(pd.read_parquet(feature(s,"1m"),columns=KEYS+["low","high","volume"]),
                        pd.read_parquet(audit(s,"1m"),columns=Q))


def batches(stack,s,t,size):
    def read(path,cols=None):
        return stack.enter_context(pq.ParquetFile(path)).iter_batches(size,columns=cols)
    streams = [read(feature(s,t),FIELDS),read(audit(s,t),Q)]
    if t=="15m":
        streams.append(read(downstream(s)[1]))
    for raw,flags,*rest in zip(*streams,strict=True):
        if rest and (rest[0].num_columns!=226 or not rest[0].select(FIELDS).equals(raw)):
            raise ValueError("Research/base mismatch")
        yield raw.to_pandas(),flags.to_pandas(),rest[0] if rest else None


def example(s,t,data,minute,cfg):
    scores = data[EVENTS].fillna(0).astype(int)
    divergence = scores[[k for k in EVENTS if "divergence" in k]].sum(axis=1)
    rank = (divergence*10+scores.volume_spike).rolling(100,min_periods=1).sum()
    mask = data.vp_poc.notna() & data.segment.eq(data.segment.shift(99))
    if not mask.any():
        return None
    i = rank.where(mask).idxmax()
    sample = data.iloc[i-99:i+1]
    end = int(data.close_time.iat[i])
    j = int(np.searchsorted(minute[0],end,side="right"))
    low,high,vol = minute[1:4,j-cfg.profile_window_minutes:j]
    hist,base,width,_ = allocate(low,high,vol,cfg.profile_bins)
    columns = ["close_time","open","high","low","close","volume","cvd","volume_spike",
               "bullish_cvd_divergence","bearish_cvd_divergence","bullish_volume_divergence",
               "bearish_volume_divergence"]
    return dict(symbol=s,tf=t,hist=hist.tolist(),base=float(base),width=float(width),
        levels=[float(v) if pd.notna(v) else None for v in data.loc[i,list(COLUMNS[:7])]],
        bars=sample[columns].astype(object).where(sample[columns].notna(),None).values.tolist())


def reports(s,t,data,err,elapsed,minute,cfg):
    key = dict(symbol=s,timeframe=t)
    valid = data.segment>0
    n = len(data)
    resets = int((valid&data.segment.ne(data.segment.shift())).sum())
    poc = data.vp_poc.dropna()
    profile = dict(**key,profiles=len(poc),coverage_pct=100*len(poc)/max(1,valid.sum()),
        mean_width=data.value_area_width.mean(),max_absolute_error=np.nanmax(err[:,0]),
        max_relative_error=np.nanmax(err[:,1]),allocated_windows=int(np.isfinite(err[:,0]).sum()),
        **{"poc_"+str(p):poc.quantile(p/100) for p in (0,10,25,50,75,90,100)})
    stats = dict(**key,total_rows=n,valid_rows=int(valid.sum()),cvd_segments=resets,
                 cvd_resets=max(0,resets-1),processing_seconds=elapsed,peak_ram_mib=peak_mb(),
                 missing_pct=100*int(data[list(COLUMNS)].isna().sum().sum())/(40*n),
                 **{k:int(data[k].sum()) for k in EVENTS})
    quality = dict(**key,invalid=int((~valid).sum()),incomplete=int(data.incomplete.sum()),
                   zero_volume=int((valid&(data.volume==0)).sum()),
                   flat=int((valid&(data.high==data.low)).sum()),nonfinite_outputs=0,
                   invalid_rows_with_features=int(data.loc[~valid,list(COLUMNS)].notna().any(axis=1).sum()))
    if quality["invalid_rows_with_features"]:
        raise ValueError("Unexpected features on excluded rows")
    coverage = [dict(**key,feature=k,available=int(data[k].count()),missing_pct=100*data[k].isna().mean(),
                     valid_missing_pct=100*data.loc[valid,k].isna().mean()) for k in COLUMNS]
    redundancy = [dict(**key,existing=k,relation=relation,valid_feed_rows=int(valid.sum()),mismatches=0)
        for k,relation in (("volume_delta","CVD increment equals 2*base buy minus base volume"),
        ("volume_ratio","prior 20 mean vs configurable prior long mean"),
        ("buy_pressure","delta_ratio = 2*buy_pressure - 1 for positive volume"),
        ("sell_pressure","delta_ratio = 1 - 2*sell_pressure for positive volume"),
        ("obv","close-direction signed volume differs from taker-side CVD"))]
    return dict(zip(NAMES,([stats],[quality],[profile],coverage,redundancy)))
    

def build(s,t,minute,files,cfg=CONFIG):
    started = time.perf_counter()
    stream = VolumeStream(s,t,cfg)
    chunks,errors = [],[]
    with ExitStack() as stack:
        for j,(f,q,original) in enumerate(batches(stack,s,t,BATCH)):
            extra,err = stream.update(f,q,minute)
            errors.append(err)
            chunks.append(pd.concat([q,f[["open","high","low","close","volume"]],extra],axis=1))
            table = pa.Table.from_pandas(pd.concat([f[KEYS],extra],axis=1),preserve_index=False)
            if j==0:
                dest = stack.enter_context(pq.ParquetWriter(files[0],table.schema,compression="zstd"))
                if original is not None:
                    empty = pd.concat([original.schema.empty_table().to_pandas(),extra.iloc[:0]],axis=1)
                    schema = pa.Schema.from_pandas(empty,preserve_index=False)
                    if len(schema)!=266 or len(set(schema.names))!=266:
                        raise ValueError("Research schema")
                    merged = stack.enter_context(pq.ParquetWriter(files[1],schema,compression="zstd",use_dictionary=False))
                    if len(files)==3:
                        text = stack.enter_context(csv.CSVWriter(str(files[2]),schema))
            dest.write_table(table)
            if original is not None:
                full = pa.Table.from_arrays(list(original.columns)+table.columns[2:],schema=schema)
                merged.write_table(full)
                if len(files)==3:
                    text.write_table(full)
    data = pd.concat(chunks,ignore_index=True)
    result = reports(s,t,data,np.vstack(errors),time.perf_counter()-started,minute,cfg)
    result["example"] = example(s,t,data,minute,cfg)
    return result

