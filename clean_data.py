"""Audit processed 1m timestamps. --write exports separate files. No imputation."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent / "data"
M = 60_000_000_000
FLAGS = ["off_grid", "invalid_close", "repeated_minute", "not_closed"]


def times(s):
    if pd.api.types.is_numeric_dtype(s) or str(s.iloc[0]).isdigit():
        a = pd.to_numeric(s, errors="raise")
        if a.isna().any() or (a % 1 != 0).any():
            raise ValueError("Missing or fractional numeric timestamp")
        a = a.astype("int64")
        units = np.searchsorted([10**11, 10**14, 10**17], [a.min(), a.max()])
        if units[0] != units[1]:
            raise ValueError("Mixed timestamp units")
        t = pd.to_datetime(a, unit=["s", "ms", "us", "ns"][units[0]], utc=True)
    else:
        t = pd.to_datetime(s, utc=True, format="mixed")
    if t.isna().any() or t.min().year < 2010 or t.max().year > 2100:
        raise ValueError("Unexpected timestamp range")
    return t.astype("datetime64[ns, UTC]").to_numpy(dtype="int64")


def classify(o, c, now):
    if (np.diff(o) < 0).any():
        raise ValueError("Unsorted opens. Review source first.")
    same = np.diff(o // M) == 0
    repeated = np.r_[False, same] | np.r_[same, False]
    return np.column_stack([o % M != 0, c-o != M-1_000_000, repeated, c >= now])


def utc(a):
    return pd.to_datetime(a, unit="ns", utc=True)


def gaps(o):
    t = o // M
    i = np.flatnonzero(np.diff(t) > 1)
    return pd.DataFrame(dict(first_missing=utc((t[i]+1)*M),
                             last_missing=utc((t[i+1]-1)*M),
                             minutes=t[i+1]-t[i]-1))


def offsets(o, c, flags):
    ix = np.flatnonzero(flags[:, 0])
    if not ix.size:
        return
    delta = o[ix] % M
    counts = pd.Series(delta).value_counts()
    print("Unique offsets", len(counts), "top ns: rows", counts.head(10).to_dict())
    cuts = np.flatnonzero(np.diff(o[ix]) != M) + 1
    runs = np.split(ix, cuts)
    print("Continuous off-grid runs", len(runs))
    for run in sorted(runs, key=len, reverse=True)[:10]:
        a, b = run[0], run[-1]
        print(len(run), "offset_ms", o[a] % M / 1e6, utc(o[a]), "to", utc(o[b]),
              "invalid_close", int(flags[run, 1].sum()))
        print("  previous close", utc(c[a-1]) if a else None,
              "last close", utc(c[b]), "next open", utc(o[b+1]) if b+1 < len(o) else None)


def run(path, write):
    symbol = path.parent.name
    stat = path.stat()
    with pq.ParquetFile(path) as src:
        names = {x.lower().replace("_", ""): x for x in src.schema_arrow.names}
        cols = [names["opentime"], names["closetime"]]
        frame = src.read(columns=cols).to_pandas(ignore_metadata=True)
        if frame.empty:
            raise ValueError("Empty input")
        o, c = [times(frame[x]) for x in cols]
        del frame
        flags = classify(o, c, pd.Timestamp.now(tz="UTC").value)
        bad = flags.any(axis=1)
        raw, clean = gaps(o), gaps(o[~bad])
        kept = int((~bad).sum())
        print(symbol, "rows", len(o), "kept", kept, "excluded", int(bad.sum()))
        print(dict(zip(FLAGS, flags.sum(axis=0).tolist())),
              "missing_before", int(raw.minutes.sum()), "missing_after", int(clean.minutes.sum()))
        offsets(o, c, flags)
        for j, name in enumerate(FLAGS):
            ix = np.flatnonzero(flags[:, j])
            if ix.size:
                print(name, "first/last UTC", utc(o[ix[0]]), utc(o[ix[-1]]), "first close", utc(c[ix[0]]))
        if not write:
            return
        if not kept:
            raise ValueError("No valid rows. Check close convention.")
        parent = ROOT / "clean" / symbol
        parent.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix="audit_", dir=parent))
        print(out)
        raw.to_csv(out / "original_gaps.csv", index=False)
        clean.to_csv(out / "clean_gaps.csv", index=False)
        issues = pd.DataFrame(flags[bad], columns=FLAGS)
        issues.insert(0, "open_utc", utc(o[bad]))
        issues.insert(1, "close_utc", utc(c[bad]))
        issues.to_csv(out / "issues.csv", index=False)
        paths = [out / "1m.parquet", out / "review.parquet"]
        with ExitStack() as stack:
            writers = [stack.enter_context(pq.ParquetWriter(p, src.schema_arrow, compression="zstd"))
                       for p in paths]
            pos = 0
            for batch in src.iter_batches(batch_size=65536):
                mask = bad[pos:pos+batch.num_rows]
                for writer, select in zip(writers, [~mask, mask]):
                    if select.any():
                        writer.write_table(pa.Table.from_batches([batch]).filter(pa.array(select)))
                pos += batch.num_rows
        if pos != len(o) or [pq.read_metadata(p).num_rows for p in paths] != [kept, len(o)-kept]:
            raise ValueError("Output row count mismatch")
        if path.stat().st_mtime_ns != stat.st_mtime_ns or path.stat().st_size != stat.st_size:
            raise RuntimeError("Input changed during export")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", type=str.upper, default="*")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    files = sorted(p for p in (ROOT / "processed").glob("*/1m.parquet")
                   if args.symbol in ("*", p.parent.name.upper()))
    if not files:
        parser.error("No matching data/processed/<symbol>/1m.parquet")
    for path in files:
        run(path, args.write)
