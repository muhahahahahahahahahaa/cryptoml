"""Verified augmentation of numeric CSV samples and full Parquet histories."""
import argparse
import ctypes
import os
from pathlib import Path
import tempfile
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.market_structure import COLUMNS as STRUCTURE
from analysis.support_resistance import (
    COLUMNS, DTYPES, EVENTS, LOG, REASONS, REQUIRED, SRConfig, SRStream, TOTAL,
)
from collectors.pattern_audit import REPORTS

STATS = REPORTS / "sr_statistics.csv"
QUALITY = REPORTS / "sr_data_quality.csv"
AUDIT = REPORTS / "sr_events.parquet"
# Optional overrides, e.g. CONFIGS["1h"] = SRConfig(expire_bars=300).
CONFIGS: dict[str, SRConfig] = {}
BATCH = 65536
EVENT_SCHEMA = pa.schema([(k, pa.string() if k in ("symbol","timeframe","event") else
                           pa.float64() if k in ("center","lower","upper","strength")
                           else pa.int64()) for k in ["symbol","timeframe",*LOG]])


def peak_mb():
    if os.name == "nt":
        from ctypes import wintypes
        class Counters(ctypes.Structure):
            _fields_ = [("cb",wintypes.DWORD),("faults",wintypes.DWORD),
                        ("peak",ctypes.c_size_t),("rest",ctypes.c_size_t*7)]
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
                wintypes.HANDLE(-1),ctypes.byref(counters),counters.cb):
            raise ctypes.WinError()
        return counters.peak / 2**20
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def schema_check(names):
    if (len(names) not in (94,TOTAL) or len(set(names))!=len(names) or
            tuple(names[74:94])!=STRUCTURE or not set(REQUIRED).issubset(names[:94]) or
            (len(names)==TOTAL and tuple(names[94:])!=COLUMNS)):
        raise ValueError("Unexpected feature schema")


class Metrics:
    def __init__(self, symbol, code):
        self.key = dict(symbol=symbol,timeframe=code)
        self.started = time.perf_counter()
        self.quality = np.zeros(len(REASONS),dtype=np.int64)
        self.breaks = self.covered = self.samples = 0
        self.strength = self.touches = 0.
        self.counts = dict.fromkeys(EVENTS,0)

    def add(self, stream, result, log):
        self.quality += np.bincount(stream.reasons,minlength=len(REASONS))
        self.breaks += stream.breaks
        self.covered += int((result.support_1.notna() | result.resistance_1.notna()).sum())
        for side in ("support","resistance"):
            self.samples += int(result[side+"_1"].count())
            self.strength += float(result[side+"_strength_1"].sum())
            self.touches += float(result[side+"_touches"].sum())
        for name,count in log.event.value_counts().items():
            self.counts[name] += int(count)

    def finish(self):
        q = dict(**self.key,total_candles=int(self.quality.sum()),valid_candles=int(self.quality[0]),
                 invalid_candles=int(self.quality[1:].sum()), timestamp_discontinuities=self.breaks,
                 **{k:int(v) for k,v in zip(REASONS[1:],self.quality[1:])})
        counts = self.counts
        stats = dict(**q, **counts,
                     role_reversal_count=sum(counts[k] for k in ("support_breakdown","resistance_breakout",
                                                                "false_breakout","false_breakdown")),
                     retest_count=counts["support_retest"]+counts["resistance_retest"],
                     average_zone_strength=self.strength/self.samples if self.samples else None,
                     average_independent_touches=self.touches/self.samples if self.samples else None,
                     zone_coverage_percentage=100*self.covered/q["valid_candles"] if q["valid_candles"] else None,
                     processing_seconds=time.perf_counter()-self.started, peak_ram_mib=peak_mb())
        return stats,q


def temporary(dest):
    fd,name = tempfile.mkstemp(dir=dest.parent,suffix=".sr.tmp")
    os.close(fd)
    return Path(name)


def csv_file(src, tmp, stream):
    rows = src.read_bytes().splitlines(keepends=True)
    schema_check(rows[0].decode("utf-8-sig").strip().split(","))
    bars = pd.read_csv(src,engine="pyarrow",usecols=REQUIRED)
    extra = stream.update(bars)
    with tmp.open("wb") as output:
        for row, new in zip(rows,extra.to_csv(index=False,lineterminator="\n").splitlines(),strict=True):
            fields = row.rstrip(b"\r\n")
            output.write(b",".join(fields.split(b",")[:94])+b","+new.encode()+row[len(fields):])
    for old, new in zip(rows,tmp.read_bytes().splitlines(),strict=True):
        if old.rstrip(b"\r\n").split(b",")[:94] != new.split(b",")[:94]:
            raise ValueError("CSV values changed")
    restored = pd.read_csv(tmp,dtype=DTYPES)
    schema_check(list(restored.columns))
    pd.testing.assert_frame_equal(extra,restored[list(COLUMNS)],rtol=1e-12,atol=1e-14)


def parquet_file(src, tmp, stream, metrics, writer):
    with pq.ParquetFile(src) as original:
        schema_check(original.schema_arrow.names)
        base = original.schema_arrow.names[:94]
        empty = original.schema_arrow.empty_table().select(base).to_pandas()
        additions = pd.DataFrame({k:pd.Series(dtype=v) for k,v in DTYPES.items()})
        schema = pa.Schema.from_pandas(pd.concat([empty,additions],axis=1),preserve_index=False)
        with pq.ParquetWriter(tmp,schema,compression="zstd",use_dictionary=False) as out:
            for batch in original.iter_batches(BATCH,columns=base):
                result,log = stream.update(batch.select(REQUIRED).to_pandas(),events=True)
                metrics.add(stream,result,log)
                if writer is not None and len(log):
                    for k,value in metrics.key.items():
                        log[k] = value
                    writer.write_table(pa.Table.from_pandas(log,schema=EVENT_SCHEMA,preserve_index=False))
                cols = list(batch.columns)+[pa.array(result[k]) for k in COLUMNS]
                out.write_table(pa.Table.from_arrays(cols,schema=schema))
        replay = SRStream(stream.symbol,stream.timeframe,stream.config,as_of_ms=stream.as_of_ms)
        with pq.ParquetFile(tmp) as check:
            if (check.metadata.num_rows!=original.metadata.num_rows or not check.metadata.num_rows or
                    check.schema_arrow.names!=base+list(COLUMNS)):
                raise ValueError("Shape verification failed")
            for a,b in zip(original.iter_batches(90001,columns=base),check.iter_batches(90001),strict=True):
                if not a.equals(b.select(base)):
                    raise ValueError("Original data changed")
                expected = replay.update(a.select(REQUIRED).to_pandas())
                for col in COLUMNS:
                    if not b.column(col).equals(pa.array(expected[col])):
                        raise ValueError("Chunk replay mismatch: "+col)
        if stream.snapshot()!=replay.snapshot():
            raise ValueError("Final states differ")


def stage(src, dest, metrics, cutoff, writer=None):
    tmp = temporary(dest)
    stream = SRStream(metrics.key["symbol"],metrics.key["timeframe"],CONFIGS,as_of_ms=cutoff)
    try:
        if dest.suffix==".csv":
            csv_file(src,tmp,stream)
        else:
            parquet_file(src,tmp,stream,metrics,writer)
        return tmp
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def augment(src, dest, code):
    return stage(src,dest,Metrics(dest.parent.name,code),time.time_ns()//1000000)


if __name__=="__main__":
    from collectors.resume_sr import run
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    run(pilot=parser.parse_args().pilot)

