"""Read-only SR checks on staged or published data."""
from collections import Counter
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.support_resistance import COLUMNS, DTYPES, EVENTS, REASONS, REQUIRED, SRStream, quality
from collectors.pattern_audit import KEYS, target
from collectors.sr_features import AUDIT, CONFIGS, QUALITY, STATS, Metrics, schema_check


def audit_inputs(keys,cutoff):
    # Do not infer invalidity from null pivots: valid warm-up bars have nulls too.
    result = []
    for symbol,code in keys:
        m = Metrics(symbol,code)
        prev = end = None
        with pq.ParquetFile(target(symbol,code,".parquet")) as f:
            schema_check(f.schema_arrow.names)
            for batch in f.iter_batches(131072,columns=REQUIRED[:7]):
                bars = batch.to_pandas()
                reasons, breaks = quality(bars,code,cutoff,prev,end)
                m.quality += np.bincount(reasons,minlength=len(REASONS))
                m.breaks += int(breaks.sum())-int(end is None)
                prev,end = bars.open_time.iloc[-1],bars.close_time.iloc[-1]
        result.append(m.finish()[1])
    table = pd.DataFrame(result)
    print("Preflight",table.sum(numeric_only=True).to_dict(),flush=True)
    return table


def check_reports(stats,quality_path,events,keys):
    frame = pd.read_csv(stats)
    q = pd.read_csv(quality_path)
    if list(zip(frame.symbol,frame.timeframe))!=keys:
        raise ValueError("Wrong report keys")
    pd.testing.assert_frame_equal(frame[q.columns],q)
    if not (q.valid_candles+q.invalid_candles==q.total_candles).all():
        raise ValueError("Quality count mismatch")
    if not q[list(REASONS[1:])].sum(axis=1).eq(q.invalid_candles).all():
        raise ValueError("Invalid reasons mismatch")
    counts = Counter()
    with pq.ParquetFile(events) as event_file:
        for batch in event_file.iter_batches(150000):
            e = batch.to_pandas()
            if (e.isna().any().any() or (e.created_at>e.close_time).any() or
                    (e.open_time>=e.close_time).any() or (e.zone_id<=0).any() or
                    (e.lower>=e.center).any() or (e.upper<=e.center).any() or
                    not e.role.isin([-1,1]).all() or
                    not e.strength.between(0,1).all()):
                raise ValueError("Invalid event record")
            delayed = e.event.isin(EVENTS[6:10])
            if ((e.break_time<=0)|(e.break_time>=e.close_time))[delayed].any():
                raise ValueError("Invalid event chronology")
            counts.update(e.groupby(["symbol","timeframe","event"]).size().to_dict())
    for row in frame.itertuples():
        for kind in EVENTS:
            if counts.pop((row.symbol,row.timeframe,kind),0)!=getattr(row,kind):
                raise ValueError((row.symbol,row.timeframe,kind))
    if counts:
        raise ValueError("Unknown event")
    return frame


def verify():
    report = check_reports(STATS,QUALITY,AUDIT,KEYS).set_index(["symbol","timeframe"])
    cutoff = time.time_ns()//1000000
    for key in KEYS:
        path = target(*key,".csv")
        sample = pd.read_csv(path,dtype=DTYPES)
        schema_check(list(sample.columns))
        data = pd.read_csv(path,engine="pyarrow",usecols=REQUIRED)
        expected = SRStream(*key,CONFIGS,as_of_ms=cutoff).update(data)
        pd.testing.assert_frame_equal(sample[list(COLUMNS)],expected,rtol=1e-12,atol=1e-14)
        stream = SRStream(*key,CONFIGS,as_of_ms=cutoff)
        metrics = Metrics(*key)
        with pq.ParquetFile(target(*key,".parquet")) as pf:
            schema_check(pf.schema_arrow.names)
            for batch in pf.iter_batches(110003,columns=REQUIRED+list(COLUMNS)):
                f = batch.select(REQUIRED).to_pandas()
                expected,log = stream.update(f,events=True)
                metrics.add(stream,expected,log)
                for name in COLUMNS:
                    if not batch.column(name).equals(pa.array(expected[name])):
                        raise ValueError((*key,name))
                if expected.loc[stream.reasons!=0].notna().any().any():
                    raise ValueError("Invalid row has zone features")
                for side in ("support","resistance"):
                    dist = expected[[f"distance_{side}_{i}" for i in (1,2,3)]].abs()
                    if (dist.diff(axis=1)<-1e-10).any().any():
                        raise ValueError("Wrong ranking")
                    for i in (1,2,3):
                        s = expected[f"{side}_strength_{i}"].dropna()
                        if not s.between(0,1).all():
                            raise ValueError("Strength outside bounds")
        for col,val in metrics.finish()[0].items():
            if col in ("symbol","timeframe","processing_seconds","peak_ram_mib"):
                continue
            actual = report.loc[key,col]
            if not (pd.isna(actual) if val is None else np.isclose(actual,val,rtol=1e-10,atol=1e-12)):
                raise ValueError((*key,col))
        print(*key,"verified",flush=True)
    print("Verified",len(KEYS),"datasets",report.total_candles.sum(),"rows")


if __name__=="__main__":
    verify()

