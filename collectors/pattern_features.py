"""Verified, bounded-memory feature augmentation without rewriting source indicators."""
import argparse
from analysis.support_resistance import TOTAL as SR_TOTAL, COLUMNS as SR_COLUMNS
from analysis.market_structure import TOTAL, COLUMNS
from collectors.structure_features import augment
import os
from pathlib import Path
import tempfile
import time

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.candlestick import (PATTERNS, INPUTS, FEATURE_COUNT, PatternStream,
                                  detect_patterns)
from collectors.pattern_audit import KEYS, audit, report, target

BATCH = 100_000
BASE = FEATURE_COUNT - len(PATTERNS)


def check_schema(names):
    if (len(names) not in (BASE, FEATURE_COUNT, TOTAL, SR_TOTAL) or not set(INPUTS).issubset(names[:BASE])
            or len(set(names)) != len(names) or set(names[:BASE]).intersection(PATTERNS)
            or (len(names) > BASE and tuple(names[BASE:FEATURE_COUNT]) != PATTERNS)
            or (len(names) >= TOTAL and tuple(names[FEATURE_COUNT:TOTAL]) != COLUMNS)
            or (len(names) == SR_TOTAL and tuple(names[TOTAL:]) != SR_COLUMNS)):
        raise ValueError(f"Unexpected schema: {names}")


class Stats:
    def __init__(self, symbol, interval):
        self.rows = 0
        self.records = {name: dict(symbol=symbol, timeframe=interval, pattern=name,
                                   occurrence_count=0, occurrence_percentage=None,
                                   first_occurrence=None, last_occurrence=None,
                                   invalid_or_excluded_windows=0) for name in PATTERNS}

    def add(self, bars, patterns):
        self.rows += len(bars)
        for name, item in self.records.items():
            col = patterns[name]
            item["invalid_or_excluded_windows"] += int(col.isna().sum())
            hits = col.to_numpy(dtype="int8", na_value=0).nonzero()[0]
            item["occurrence_count"] += len(hits)
            if len(hits):
                for key, i in (("first_occurrence", hits[0]), ("last_occurrence", hits[-1])):
                    if key == "last_occurrence" or item[key] is None:
                        item[key] = pd.Timestamp(int(bars.open_time.iloc[i]), unit="ms", tz="UTC").isoformat()

    def finish(self):
        for item in self.records.values():
            n = self.rows - item["invalid_or_excluded_windows"]
            if n:
                item["occurrence_percentage"] = 100 * item["occurrence_count"] / n
        return list(self.records.values())


def parquet(source, tmp, code, stats, cutoff):
    stream = PatternStream(code, as_of_ms=cutoff)
    with pq.ParquetFile(source) as src:
        names = src.schema_arrow.names
        check_schema(names)
        base = names[:BASE]
        if not src.metadata.num_rows:
            raise ValueError("Empty history")
        # Generate pandas metadata for nullable integer columns without materializing history.
        empty = src.schema_arrow.empty_table().select(base).to_pandas()
        for name in PATTERNS:
            empty[name] = pd.Series(dtype="Int8")
        schema = pa.Schema.from_pandas(empty, preserve_index=False)
        with pq.ParquetWriter(tmp, schema, compression="zstd", use_dictionary=False) as writer:
            for batch in src.iter_batches(batch_size=BATCH, columns=base):
                source_table = pa.Table.from_batches([batch])
                bars = source_table.select(INPUTS).to_pandas()
                flags = stream.update(bars)
                stats.add(bars, flags)
                arrays = list(source_table.columns) + [pa.array(flags[k]) for k in PATTERNS]
                writer.write_table(pa.Table.from_arrays(arrays, schema=schema))
        # Independent read-back with different chunk boundaries. Null masks are significant.
        verify = PatternStream(code, as_of_ms=cutoff)
        with pq.ParquetFile(tmp) as check:
            if (check.metadata.num_rows != src.metadata.num_rows or
                    check.schema_arrow.names != base + list(PATTERNS)):
                raise ValueError("Parquet shape changed")
            size = 131072
            for old, new in zip(src.iter_batches(size, columns=base), check.iter_batches(size), strict=True):
                if not old.equals(new.select(base)):
                    raise ValueError("Base values or order changed")
                expected = verify.update(old.select(INPUTS).to_pandas())
                for name in PATTERNS:
                    if not new.column(name).equals(pa.array(expected[name])):
                        raise ValueError(f"Pattern verification failed: {name}")


def short_csv(source, tmp, code, cutoff):
    # Existing feature CSVs are numeric. Copy the first 49 fields as literal bytes.
    lines = source.read_bytes().splitlines(keepends=True)
    names = lines[0].decode("utf-8-sig").strip().split(",")
    check_schema(names)
    bars = pd.read_csv(source, usecols=INPUTS, engine="pyarrow")
    flags = detect_patterns(bars, code, as_of_ms=cutoff)
    additions = flags.to_csv(index=False, lineterminator="\n").splitlines()
    with tmp.open("wb") as out:
        for row, extra in zip(lines, additions, strict=True):
            content = row.rstrip(b"\r\n")
            prefix = b",".join(content.split(b",")[:BASE])
            out.write(prefix + b"," + extra.encode() + row[len(content):])
    saved = pd.read_csv(tmp, dtype={k:"Int8" for k in PATTERNS})
    check_schema(list(saved.columns))
    pd.testing.assert_frame_equal(flags, saved[list(PATTERNS)])
    for before, after in zip(lines, tmp.read_bytes().splitlines(), strict=True):
        if before.rstrip(b"\r\n").split(b",")[:BASE] != after.split(b",")[:BASE]:
            raise ValueError("CSV base changed")


def stage(source, code, stats, cutoff, *, csv_file=False):
    fd, name = tempfile.mkstemp(dir=source.parent, suffix=".patterns.tmp")
    os.close(fd)
    tmp = Path(name)
    try:
        if csv_file:
            short_csv(source, tmp, code, cutoff)
        else:
            parquet(source, tmp, code, stats, cutoff)
        # Only publish once both feature layers have been verified.
        dest = source.with_suffix(".csv" if csv_file else ".parquet")
        enriched = augment(tmp, dest, code)
        tmp.unlink()
        return enriched
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def publish_base(source, dest):
    """Pipeline hook. Source is the temporary 49-column file, never the working file."""
    code = "1M" if dest.stem == "1mo" else dest.stem
    stats = Stats(dest.parent.name, code)
    tmp = stage(source, code, stats, time.time_ns()//1_000_000, csv_file=dest.suffix==".csv")
    try:
        tmp.replace(dest)
        source.unlink()
    finally:
        tmp.unlink(missing_ok=True)


def migrate(pilot=False):
    start = time.perf_counter()
    audit()
    cutoff = time.time_ns()//1_000_000
    pending, records = [], []
    keys = [("BTCUSDT", "15m")] if pilot else KEYS
    try:
        for symbol, code in keys:
            stats = Stats(symbol, code)
            for suffix in (".csv", ".parquet"):
                path = target(symbol, code, suffix)
                info = path.stat()
                tmp = stage(path, code, stats, cutoff, csv_file=suffix==".csv")
                pending.append((tmp, path, info))
            records.extend(stats.finish())
            print(symbol, code, stats.rows, "verified", round(time.perf_counter()-start, 2), flush=True)
        if len(records) != len(keys)*len(PATTERNS):
            raise ValueError("Incomplete statistics")
        if pilot:
            print("Pilot hits", sum(x["occurrence_count"] for x in records))
            return
        for tmp, path, info in pending:
            current = path.stat()
            if (info.st_size, info.st_mtime_ns) != (current.st_size, current.st_mtime_ns):
                raise RuntimeError(f"Concurrent change: {path}")
        # No working file is replaced until all datasets have passed verification.
        for tmp, path, info in pending:
            tmp.replace(path)
        report(records, "pattern_statistics.csv")
        print("Completed seconds", round(time.perf_counter()-start, 2), flush=True)
    finally:
        for tmp, _, _ in pending:
            tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", action="store_true", help="Verify BTCUSDT 15m without publishing")
    migrate(parser.parse_args().pilot)

