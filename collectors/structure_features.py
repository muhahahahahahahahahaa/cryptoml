"""Local migration of verified 74-column histories. No historical downloads."""
import argparse
import os
from pathlib import Path
import shutil
import tempfile
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.candlestick import INPUTS, PATTERNS
from analysis.support_resistance import TOTAL as SR_TOTAL, COLUMNS as SR_COLUMNS
from analysis.market_structure import COLUMNS, DTYPES, FLAGS, TOTAL, StructureStream, market_structure
from collectors.pattern_audit import KEYS, REPORTS, audit, target

BATCH = 100_000
STATS = REPORTS / "market_structure_statistics.csv"
EVENTS = REPORTS / "market_structure_events.parquet"
EVENT_SCHEMA = pa.schema([
    ("symbol", pa.string()), ("timeframe", pa.string()), ("event", pa.string()),
    ("pivot_open_ms", pa.int64()), ("level", pa.float64()),
    ("confirmation_open_ms", pa.int64()), ("confirmation_close_ms", pa.int64()),
])


def check_names(names):
    if (len(names) not in (74, TOTAL, SR_TOTAL) or tuple(names[49:74]) != PATTERNS or
            len(set(names)) != len(names) or not set(INPUTS).issubset(names[:49]) or
            (len(names) >= TOTAL and tuple(names[74:TOTAL]) != COLUMNS)
            or (len(names) == SR_TOTAL and tuple(names[TOTAL:]) != SR_COLUMNS)):
        raise ValueError("Unexpected base or structure schema")


class Statistics:
    def __init__(self, pair, code):
        self.pair, self.code = pair, code
        self.n = self.valid = self.runs = self.strength = 0
        self.counts = dict.fromkeys(FLAGS, 0)
        self.states = np.zeros(3, dtype=np.int64)
        self.last = -2

    def add(self, result, valid):
        self.n += len(result)
        self.valid += int(valid.sum())
        for name in FLAGS:
            self.counts[name] += int(result[name].sum())
        trend = result.market_trend.to_numpy(dtype=np.int8, na_value=-2)
        self.states += np.bincount(trend[trend >= -1]+1, minlength=3)
        self.runs += int(((trend != -2) & (trend != np.r_[self.last,trend[:-1]])).sum())
        self.last = trend[-1]
        self.strength += float(result.trend_strength.sum())

    def record(self):
        known = int(self.states.sum())
        pct = 100*self.states/known if known else [None]*3
        return dict(symbol=self.pair, timeframe=self.code, total_candles=self.n,
                    valid_candles=self.valid, invalid_candles=self.n-self.valid,
                    **{k+"_count": v for k,v in self.counts.items()},
                    bullish_trend_percentage=pct[2], bearish_trend_percentage=pct[0],
                    neutral_trend_percentage=pct[1], trend_candles=known,
                    average_trend_duration=known/self.runs if self.runs else None,
                    average_trend_strength=self.strength/known if known else None)


def temporary(path):
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".structure.tmp")
    os.close(fd)
    return Path(name)


def csv_features(source, tmp, code, cutoff):
    # Short local numeric CSV samples. Never reformat the original numeric literals.
    rows = source.read_bytes().splitlines(keepends=True)
    check_names(rows[0].decode("utf-8-sig").strip().split(","))
    bars = pd.read_csv(source, engine="pyarrow", usecols=INPUTS)
    result = market_structure(bars, code, as_of_ms=cutoff)
    additions = result.to_csv(index=False, lineterminator="\n").splitlines()
    with tmp.open("wb") as f:
        for row, extra in zip(rows, additions, strict=True):
            content = row.rstrip(b"\r\n")
            f.write(b",".join(content.split(b",")[:74])+b","+extra.encode()+row[len(content):])
    for a,b in zip(rows, tmp.read_bytes().splitlines(), strict=True):
        if a.rstrip(b"\r\n").split(b",")[:74] != b.split(b",")[:74]:
            raise ValueError("CSV original fields changed")
    restored = pd.read_csv(tmp, dtype=DTYPES)
    check_names(list(restored.columns))
    pd.testing.assert_frame_equal(result, restored[list(COLUMNS)], rtol=1e-12, atol=1e-14)


def parquet_features(source, tmp, stats, cutoff, writer=None):
    stream = StructureStream(stats.code, as_of_ms=cutoff)
    with pq.ParquetFile(source) as src:
        check_names(src.schema_arrow.names)
        base = src.schema_arrow.names[:74]
        empty = src.schema_arrow.empty_table().select(base).to_pandas()
        for name, dtype in DTYPES.items():
            empty[name] = pd.Series(dtype=dtype)
        schema = pa.Schema.from_pandas(empty, preserve_index=False)
        with pq.ParquetWriter(tmp, schema, compression="zstd", use_dictionary=False) as out:
            for batch in src.iter_batches(BATCH, columns=base):
                bars = batch.select(INPUTS).to_pandas()
                result, log = stream.update(bars, events=True)
                stats.add(result, stream.valid)
                if writer is not None and len(log):
                    log["symbol"], log["timeframe"] = stats.pair, stats.code
                    writer.write_table(pa.Table.from_pandas(log, schema=EVENT_SCHEMA, preserve_index=False))
                columns = list(batch.columns)+[pa.array(result[name]) for name in COLUMNS]
                out.write_table(pa.Table.from_arrays(columns, schema=schema))
        # Recompute on different boundaries, compare every value, original and new.
        replay = StructureStream(stats.code, as_of_ms=cutoff)
        with pq.ParquetFile(tmp) as saved:
            if saved.metadata.num_rows != src.metadata.num_rows or not stats.n:
                raise ValueError("Invalid row count")
            check_names(saved.schema_arrow.names)
            for old, new in zip(src.iter_batches(131072, columns=base),
                                saved.iter_batches(131072), strict=True):
                if not old.equals(new.select(base)):
                    raise ValueError("Original columns changed")
                expected = replay.update(old.select(INPUTS).to_pandas())
                for name in COLUMNS:
                    if not new.column(name).equals(pa.array(expected[name])):
                        raise ValueError(f"Structure replay mismatch: {name}")


def stage(source, dest, stats, cutoff, writer=None):
    tmp = temporary(dest)
    try:
        if dest.suffix == ".csv":
            csv_features(source, tmp, stats.code, cutoff)
        else:
            parquet_features(source, tmp, stats, cutoff, writer)
        from collectors.sr_features import augment as append_sr
        enriched = append_sr(tmp, dest, stats.code)
        tmp.unlink()
        return enriched
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def augment(source, dest, code):
    return stage(source, dest, Statistics(dest.parent.name, code), time.time_ns()//1_000_000)


def commit(pending):
    """Keep hard links to old versions until all replacements succeed."""
    backups, replaced = {}, []
    try:
        for tmp, dest, info in pending:
            if info is not None:
                current = dest.stat()
                if (info.st_size, info.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
                    raise RuntimeError(f"Concurrent change to {dest}")
                backup = tmp.with_suffix(".previous")
                os.link(dest, backup)
                backups[dest] = backup
            elif dest.exists():
                raise RuntimeError(f"Unexpected new file {dest}")
        for tmp, dest, _ in pending:
            tmp.replace(dest)
            replaced.append(dest)
    except BaseException:
        for dest in reversed(replaced):
            if dest in backups:
                backups.pop(dest).replace(dest)
            else:
                dest.unlink()
        raise
    finally:
        for backup in backups.values():
            backup.unlink(missing_ok=True)


def migrate(pilot=False):
    from collectors.verify_structure import check_reports
    start = time.perf_counter()
    audit()
    cutoff = time.time_ns()//1_000_000
    keys = [("BTCUSDT","15m")] if pilot else KEYS
    if not pilot:
        required = sum(target(*key, ".parquet").stat().st_size for key in keys)*2 + 2**30
        free = shutil.disk_usage(REPORTS).free
        print("Disk free", free, "budget", required, flush=True)
        if free < required:
            raise OSError("Insufficient staging space")
    pending, records = [], []
    try:
        event_path = temporary(EVENTS)
        pending.append((event_path, EVENTS, EVENTS.stat() if EVENTS.exists() else None))
        with pq.ParquetWriter(event_path, EVENT_SCHEMA, compression="zstd") as writer:
            for pair, code in keys:
                stats = Statistics(pair, code)
                for suffix in (".csv", ".parquet"):
                    path = target(pair, code, suffix)
                    info = path.stat()
                    tmp = stage(path, path, stats, cutoff, writer)
                    pending.append((tmp, path, info))
                records.append(stats.record())
                print(pair, code, stats.n, "verified", round(time.perf_counter()-start, 2), flush=True)
        stats_path = temporary(STATS)
        pending.append((stats_path, STATS, STATS.stat() if STATS.exists() else None))
        pd.DataFrame(records).to_csv(stats_path, index=False)
        check_reports(stats_path, event_path, keys)
        if pilot:
            print(records[0])
        else:
            commit(pending)
        print("Elapsed seconds", round(time.perf_counter()-start,2))
    finally:
        for tmp, _, _ in pending:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true")
    migrate(parser.parse_args().pilot)

