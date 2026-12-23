"""Build separate full-length 15m snapshots. Never mutate source data."""
import argparse
from pathlib import Path
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq

from analysis.multi_timeframe import (ADDED, EVENTS, FEATURES, FRAMES, HIGHER, MTFConfig,
                                      MTFStream, SOURCE, TOTAL, Feed, STEPS)
from analysis.support_resistance import quality
from collectors.historical import DATA, PAIRS, CANDLE_LIMITS
from collectors.pattern_audit import REPORTS
from collectors.sr_features import peak_mb, schema_check

BATCH = 32768
CONFIG = MTFConfig()
ROOT = DATA / "mtf"
STATS = REPORTS/"mtf_statistics.csv"
AUDIT = REPORTS/"mtf_alignment_audit.parquet"
QUALITY = REPORTS/"mtf_data_quality.csv"
ZERO = REPORTS/"zero_range_analysis.csv"


def source_path(symbol, tf, market="spot"):
    if symbol not in PAIRS or tf not in CANDLE_LIMITS or market not in ("spot","usdm"):
        raise ValueError("Unsupported research key")
    root = DATA/"features"
    if market=="usdm":
        root = root/"usdm"
    return root/symbol/(("1mo" if tf=="1M" else tf)+".parquet")


def load_context(symbol, market="spot"):
    result = {}
    for tf in HIGHER:
        path = source_path(symbol,tf,market)
        names = pq.read_schema(path).names
        optional = [k for k in ("symbol","market","venue","timeframe","available_time") if k in names]
        result[tf] = Feed(symbol,tf,pd.read_parquet(path,columns=SOURCE+optional),market)
    return result


class Metrics:
    def __init__(self, symbol):
        self.data = dict(symbol=symbol,total_15m_candles=0,valid_base_candles=0,
                         valid_aligned_candles=0,full_timeframe_coverage=0,
                         bullish_alignment_count=0,bearish_alignment_count=0,
                         mixed_trend_count=0,neutral_trend_count=0,
                         insufficient_trend_count=0,support_confluence_count=0,
                         resistance_confluence_count=0,future_timestamp_violations=0,
                         stale_timestamp_violations=0)
        for tf in HIGHER:
            self.data["missing_"+tf]=0
            for event in EVENTS:
                self.data[tf+"_unique_"+event]=0

    def add(self, f, audit):
        d = self.data
        base = audit.base_valid.to_numpy()
        d["total_15m_candles"] += len(f)
        d["valid_base_candles"] += int(base.sum())
        present = []
        for tf in HIGHER:
            p = "tf"+tf+"_"
            end = audit[p+"end_ms"]
            available = audit[p+"available_ms"]
            present.append(end.notna().to_numpy())
            d["missing_"+tf] += int((base & end.isna()).sum())
            expected = audit.decision_ms//STEPS[tf]*STEPS[tf]
            d["future_timestamp_violations"] += int(((available>audit.decision_ms)|(end>available)).sum())
            d["stale_timestamp_violations"] += int((end!=expected).sum())
            for event in EVENTS:
                d[tf+"_unique_"+event] += int((audit[p+"new_source"] & (f[p+event]==1)).sum())
        number = np.stack(present).sum(axis=0)
        d["valid_aligned_candles"] += int((number>0).sum())
        d["full_timeframe_coverage"] += int((number==3).sum())
        d["bullish_alignment_count"] += int((f.mtf_trend_alignment==1).sum())
        d["bearish_alignment_count"] += int((f.mtf_trend_alignment==-1).sum())
        d["neutral_trend_count"] += int(((f.mtf_valid_count>=2)&(f.mtf_valid_count==f.mtf_neutral_count)).sum())
        d["mixed_trend_count"] += int(((f.mtf_trend_alignment==0)&
                                      (f.mtf_valid_count!=f.mtf_neutral_count)).sum())
        d["insufficient_trend_count"] += int((f.mtf_valid_count<2).sum())
        for side in ("support","resistance"):
            d[side+"_confluence_count"] += int(f["mtf_"+side+"_confluence"].sum())

    def finish(self):
        d = self.data
        d["full_timeframe_coverage_pct"] = 100*d["full_timeframe_coverage"]/max(1,d["valid_base_candles"])
        if d["future_timestamp_violations"] or d["stale_timestamp_violations"]:
            raise ValueError("Alignment violation")
        return d


def generate(symbol, paths, cutoff, config=CONFIG):
    from contextlib import ExitStack
    start = time.perf_counter()
    stream = MTFStream(symbol,load_context(symbol),config,as_of_ms=cutoff)
    metrics = Metrics(symbol)
    with ExitStack() as stack:
        src = stack.enter_context(pq.ParquetFile(source_path(symbol,"15m")))
        schema_check(src.schema_arrow.names)
        if len(src.schema_arrow.names)!=124 or not src.metadata.num_rows:
            raise ValueError("Expected a populated 124-column base")
        for i,batch in enumerate(src.iter_batches(BATCH)):
            # Pass only engine inputs through pandas. Preserve Arrow base fields verbatim.
            base = batch.select(SOURCE+["atr_14"]).to_pandas()
            f,audit = stream.update(Feed(symbol,"15m",base))
            metrics.add(f,audit)
            flags = f[list(ADDED)]
            if i==0:
                empty = pd.concat([src.schema_arrow.empty_table().to_pandas(),flags.iloc[:0]],axis=1)
                schema = pa.Schema.from_pandas(empty,preserve_index=False)
                if len(schema)!=TOTAL:
                    raise ValueError("MTF schema mismatch")
                parquet = stack.enter_context(pq.ParquetWriter(paths[0],schema,compression="zstd",use_dictionary=False))
                text = stack.enter_context(csv.CSVWriter(str(paths[1]),schema))
                log = stack.enter_context(pq.ParquetWriter(paths[2],pa.Schema.from_pandas(audit,preserve_index=False),
                                                          compression="zstd"))
            table = pa.Table.from_arrays(list(batch.columns)+[pa.array(flags[k]) for k in ADDED],schema=schema)
            parquet.write_table(table)
            text.write_table(table)
            log.write_table(pa.Table.from_pandas(audit,preserve_index=False))
    return dict(**metrics.finish(), processing_seconds=time.perf_counter()-start, peak_ram_mib=peak_mb())


def _run(ok, continuous, carry):
    pos = np.arange(len(ok))
    begins = ~continuous | ~ok | ~np.r_[carry>0,ok[:-1]]
    if continuous[0] and carry and ok[0]:
        begins[0] = False
    last = np.maximum.accumulate(np.where(begins,pos,-carry))
    return np.where(ok,pos-last+1,0)


def zero_ranges(symbol,cutoff):
    """Counterfactual window eligibility only. No indicators or signals are recomputed."""
    rows = []
    for tf in CANDLE_LIMITS:
        state = [0,0,0]
        previous = last = None
        with pq.ParquetFile(source_path(symbol,tf)) as src:
            for batch in src.iter_batches(131072,columns=SOURCE[:7]+["number_of_trades"]):
                f = batch.to_pandas()
                reasons, breaks = quality(f,tf,cutoff,previous,last)
                breaks[0] = last is not None and breaks[0]
                previous,last = f.open_time.iloc[-1],f.close_time.iloc[-1]
                flat = (f.high==f.low).to_numpy()
                positive = (f.volume>0).to_numpy()
                valid = reasons==0
                allowed = (reasons==6)&(f.volume.to_numpy()>=0)
                runs = []
                for i,ok in enumerate((valid,valid|(allowed&positive),valid|allowed)):
                    run = _run(ok,~breaks,state[i])
                    runs.append(run)
                    state[i] = int(run[-1])
                invalid_price = ((f.low<=0)|(f.high<f.low)|(f.open>f.high)|(f.open<f.low)|
                                 (f.close>f.high)|(f.close<f.low)).to_numpy()
                invalid_price = invalid_price | ~np.isfinite(f[["open","high","low","close"]].to_numpy()).all(axis=1)
                metrics = dict(rows=np.ones(len(f),np.int64),invalid_rows=~valid,
                               timestamp_discontinuities=breaks,timestamp_problems=(reasons==1)|(reasons==2),
                               invalid_ohlc=invalid_price,zero_range=flat,zero_range_primary=reasons==6,
                               zero_range_positive_volume=flat&positive,
                               zero_range_zero_volume=flat&(f.volume.to_numpy()==0),
                               zero_range_positive_trades=flat&(f.number_of_trades.to_numpy()>0))
                for width in (7,14):
                    for j,name in ((1,"positive_volume"),(2,"all_flat")):
                        metrics[f"lost_valid_{width}_bar_windows_{name}"] = (
                            valid & (runs[0]<width) & (runs[j]>=width))
                by_year = pd.DataFrame(metrics).groupby(pd.to_datetime(f.open_time,unit="ms",utc=True).dt.year).sum()
                by_year.index.name = "year"
                rows.append(by_year.reset_index().assign(symbol=symbol,timeframe=tf))
    return pd.concat(rows).groupby(["symbol","timeframe","year"],as_index=False).sum()


if __name__=="__main__":
    from collectors.resume_mtf import run
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot",action="store_true")
    run(pilot=parser.parse_args().pilot)


