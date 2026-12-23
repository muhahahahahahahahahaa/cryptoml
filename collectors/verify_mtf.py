"""Verify every output, including every source identity, availability and CSV field."""
import json
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.parquet as pq

from analysis.multi_timeframe import (ADDED, FEATURES, HIGHER, FRAMES, SOURCE, STEPS, TOTAL,
                                      Feed, MTFStream, prepare)
from collectors.historical import PAIRS
from collectors.mtf_features import (CONFIG, AUDIT, QUALITY, STATS, ZERO, Metrics, load_context,
                                     source_path)


class CSVRows:
    def __init__(self,path,schema):
        self.reader = csv.open_csv(str(path),convert_options=csv.ConvertOptions(column_types=schema),
                                   read_options=csv.ReadOptions(block_size=2**22))
        if self.reader.schema.names!=schema.names:
            raise ValueError("CSV header mismatch")
        self.tail = None

    def compare(self,batch):
        n = len(batch)
        parts = []
        while n:
            if self.tail is None or not len(self.tail):
                self.tail = self.reader.read_next_batch()
            take = min(n,len(self.tail))
            parts.append(self.tail.slice(0,take))
            self.tail = self.tail.slice(take)
            n -= take
        if not pa.Table.from_batches(parts).equals(pa.Table.from_batches([batch])):
            raise ValueError("CSV and Parquet mismatch")

    def finish(self):
        if (self.tail is not None and len(self.tail)) or next(self.reader,None) is not None:
            raise ValueError("Trailing CSV rows")
        self.reader.close()


def verify_symbol(symbol,paths,cutoff,config=CONFIG):
    feeds = load_context(symbol)
    stream = MTFStream(symbol,feeds,config,as_of_ms=cutoff)
    metrics = Metrics(symbol)
    lookup = {}
    for tf in HIGHER:
        f,t,a,valid = prepare(feeds[tf].frame,tf,cutoff,config.latency_ms[FRAMES.index(tf)])
        lookup[tf] = (pd.Index(t[valid]),a[valid])
    seen = dict.fromkeys(HIGHER,-1)
    with (pq.ParquetFile(source_path(symbol,"15m")) as src, pq.ParquetFile(paths[0]) as result,
          pq.ParquetFile(paths[2]) as log):
        names = src.schema_arrow.names
        if result.schema_arrow.names!=names+list(ADDED) or len(names)+len(ADDED)!=TOTAL:
            raise ValueError("Expected exactly 196 ordered fields")
        if not src.metadata.num_rows==result.metadata.num_rows==log.metadata.num_rows:
            raise ValueError("Row count changed")
        reader = CSVRows(paths[1],result.schema_arrow)
        for before,after,events in zip(*(pf.iter_batches(40961) for pf in (src,result,log)),strict=True):
            if not before.equals(after.select(names)):
                raise ValueError("Original 124 fields changed")
            reader.compare(after)
            f = before.select(SOURCE+["atr_14"]).to_pandas()
            expected,audit = stream.update(Feed(symbol,"15m",f))
            pd.testing.assert_frame_equal(audit,events.to_pandas(),check_exact=True)
            for k in ADDED:
                if not after.column(k).equals(pa.array(expected[k])):
                    raise ValueError("Replay mismatch "+k)
            for tf in HIGHER:
                p = "tf"+tf+"_"
                ends = audit[p+"end_ms"]
                mask = ends.notna().to_numpy()
                actual = ends[mask].to_numpy(dtype=np.int64)
                decision = audit.decision_ms.to_numpy()[mask]
                available = audit[p+"available_ms"][mask].to_numpy(dtype=np.int64)
                index, receipt = lookup[tf]
                ix = index.get_indexer(actual)
                if ((ix<0).any() or not np.array_equal(receipt[ix],available)
                        or (available>decision).any() or (actual>available).any()
                        or not np.array_equal(actual,decision-decision%STEPS[tf])):
                    raise ValueError("Unverified, future or stale alignment "+p)
                if len(actual):
                    first = np.diff(actual,prepend=seen[tf])>0
                    if not np.array_equal(first,audit[p+"new_source"].to_numpy()[mask]):
                        raise ValueError("Repeated source marked new")
                    seen[tf] = int(actual[-1])
                if not expected.loc[~mask,[p+k for k in FEATURES]].isna().all().all():
                    raise ValueError("Unmatched source has values")
            if not expected.mtf_trend_score.dropna().between(-1,1).all():
                raise ValueError("Out-of-range score")
            metrics.add(expected,audit)
        reader.finish()
    return metrics.finish()


def verify():
    from collectors.resume_mtf import destinations, dependencies, manifest_path, digest
    manifest = json.loads(manifest_path().read_text())
    stats = pd.read_csv(STATS).set_index("symbol")
    quality = pd.read_csv(QUALITY).set_index("symbol")
    zero = pd.read_csv(ZERO)
    if (list(stats.index)!=PAIRS or list(quality.index)!=PAIRS or
            zero.groupby(["symbol","timeframe"]).ngroups!=63):
        raise ValueError("Invalid report keys")
    position = 0
    with pq.ParquetFile(AUDIT) as audit:
        for symbol in PAIRS:
            paths = destinations(symbol)
            entry = manifest[symbol]
            if entry["signature"]!=dependencies(symbol,CONFIG):
                raise ValueError("Stale MTF inputs or configuration: "+symbol)
            count = int(stats.loc[symbol,"total_15m_candles"])
            if [digest(p) for p in paths] != entry["digests"]:
                raise ValueError("Output digest mismatch "+symbol)
            if quality.loc[symbol,"invalid_base_candles"] != count-stats.loc[symbol,"valid_base_candles"]:
                raise ValueError("Invalid base count mismatch "+symbol)
            groups = []
            while sum(len(g) for g in groups)<count:
                groups.append(audit.read_row_group(position))
                position += 1
            import tempfile
            from pathlib import Path
            with tempfile.TemporaryDirectory() as folder:
                part = Path(folder)/"audit.parquet"
                pq.write_table(pa.concat_tables(groups),part)
                actual = verify_symbol(symbol,(*paths,part),entry["cutoff"])
            for k,v in actual.items():
                if k!="symbol" and not np.isclose(stats.loc[symbol,k],v,rtol=1e-12):
                    raise ValueError((symbol,k))
                if k in quality.columns and quality.loc[symbol,k]!=v:
                    raise ValueError((symbol,k))
            print(symbol,count,"verified",flush=True)
        if position!=audit.num_row_groups:
            raise ValueError("Unreferenced audit rows")
    print("Verified",int(stats.total_15m_candles.sum()),"rows",TOTAL,"columns")


if __name__=="__main__":
    verify()


