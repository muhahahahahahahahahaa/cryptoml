"""Read-only 1m audit. Numeric timestamps are Unix milliseconds, dates are UTC."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

DATA = Path(__file__).resolve().parent / "data"
MINUTE = 60_000


def utc(ms):
    return pd.Timestamp(int(ms), unit="ms", tz="UTC")


def millis(column):
    if pd.api.types.is_integer_dtype(column):
        return column.to_numpy(dtype="int64")
    if pd.api.types.is_numeric_dtype(column):
        raise ValueError("Expected integer milliseconds or timestamps")
    times = pd.to_datetime(column, utc=True, errors="raise")
    if times.isna().any() or not times.eq(times.dt.floor("ms")).all():
        raise ValueError("Missing timestamp or sub-millisecond precision")
    return times.dt.as_unit("ms").astype("int64").to_numpy()


def audit(market, symbol, files, monthly):
    if not files:
        raise ValueError("No monthly Parquet files")
    opens = []
    invalid_close = 0
    for path in files:
        names = pq.read_schema(path).names
        cols = ["open_time", "close_time"]
        cols.extend(k for k in ("market", "symbol") if monthly or k in names)
        df = pd.read_parquet(path, columns=cols)
        if df.empty or df.isna().any().any():
            raise ValueError(f"Empty file or null values: {path}")
        for name, expected in (("market", market), ("symbol", symbol)):
            if name in df and not df[name].str.upper().eq(expected.upper()).all():
                raise ValueError(f"Invalid {name}: {path}")
        t, c = millis(df.open_time), millis(df.close_time)
        if monthly:
            start = pd.Timestamp(path.stem[-7:] + "-01", tz="UTC")
            end = start + pd.offsets.MonthBegin(1)
            if utc(t.min()) < start or utc(t.max()) >= end:
                raise ValueError(f"Wrong month: {path}")
        invalid_close += int(np.count_nonzero(c - t != MINUTE - 1))
        opens.append(t)

    t = np.concatenate(opens) if len(opens) > 1 else opens[0]
    out_of_order = int(np.count_nonzero(np.diff(t) < 0))
    aligned = t % MINUTE == 0
    off_grid = len(t) - int(aligned.sum())
    duplicates = len(t) - len(np.unique(t))
    # Count each occupied UTC minute even if its open is misaligned.
    timeline = np.unique(t // MINUTE) * MINUTE
    repeated_minutes = len(t) - len(timeline)

    breaks = np.flatnonzero(np.diff(timeline) > MINUTE)
    missing = (int(timeline[-1]) - int(timeline[0])) // MINUTE + 1 - len(timeline)
    gaps = []
    for i in breaks:
        before, after = utc(timeline[i]), utc(timeline[i+1])
        cross = (before.year, before.month) != (after.year, after.month)
        gaps.append((cross, utc(timeline[i]+MINUTE), utc(timeline[i+1]-MINUTE),
                     (int(timeline[i+1])-int(timeline[i])) // MINUTE - 1))
    stats = Counter(files=len(files), rows=len(t), duplicates=duplicates, repeated_minutes=repeated_minutes, missing_1m=missing,
                    gaps=len(gaps), month_breaks=sum(g[0] for g in gaps),
                    invalid_close=invalid_close, off_grid=off_grid, out_of_order=out_of_order)
    print(f"{market} {symbol} |", *[f"{k}={v}" for k,v in stats.items()])
    print(f"  UTC: {utc(t.min())} to {utc(t.max())}")
    for cross, first, last, n in sorted(gaps, key=lambda g: not g[0])[:5]:
        print(f"  {'Month gap' if cross else 'Gap'}: {first} to {last} ({n} min)")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="*", type=str.upper)
    parser.add_argument("--market", default="*", type=str.lower)
    args = parser.parse_args()
    groups = {}
    for folder in (DATA / "raw" / "candles").glob("*/*/1m"):
        symbol = folder.parent.name.upper()
        market = folder.parent.parent.name.lower()
        groups[market, symbol] = (sorted(folder.glob(f"{symbol}-1m-????-??.parquet")), True)
    for path in (DATA / "processed").glob("*/1m.parquet"):
        groups.setdefault(("spot", path.parent.name.upper()), ([path], False))
    for path in (DATA / "processed").glob("*/*/1m.parquet"):
        groups.setdefault((path.parent.parent.name.lower(), path.parent.name.upper()), ([path], False))
    totals = defaultdict(Counter)
    errors = 0
    for (market, symbol), (paths, monthly) in sorted(groups.items()):
        if args.symbol not in ("*", symbol) or args.market not in ("*", market):
            continue
        try:
            totals[market].update(audit(market, symbol, paths, monthly))
        except Exception as exc:
            errors += 1
            print(f"ERROR {market} {symbol}: {exc}")
    if not totals and not errors:
        parser.error("No matching 1m Parquet datasets")
    for market, stats in totals.items():
        print(f"TOTAL {market}", *[f"{k}={v}" for k,v in stats.items()])
    if args.market == "*" and not any(m != "spot" for m, _ in groups):
        print("Futures: no data found")
    print("Checked between first and last observed opens only. Gap examples limited to five per dataset.")
    return int(bool(errors or any(v for s in totals.values() for k,v in s.items()
                                  if k not in ("files", "rows"))))


if __name__ == "__main__":
    raise SystemExit(main())

