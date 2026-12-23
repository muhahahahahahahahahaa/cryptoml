"""Read-only reconciliation of published CSV, Parquet, statistics and event logs."""
import argparse
from collections import Counter
import time

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from analysis.candlestick import INPUTS, timestamps
from analysis.market_structure import COLUMNS, DTYPES, FLAGS, StructureStream, market_structure
from collectors.pattern_audit import KEYS, target
from collectors.structure_features import STATS, EVENTS, Statistics, check_names


def check_reports(stats_path, event_path, keys):
    stats = pd.read_csv(stats_path).set_index(["symbol","timeframe"])
    if not stats.index.is_unique or set(stats.index) != set(keys):
        raise ValueError("Statistics key mismatch")
    counts = Counter()
    with pq.ParquetFile(event_path) as pf:
        for batch in pf.iter_batches(150000):
            log = batch.to_pandas()
            if ((log.pivot_open_ms >= log.confirmation_open_ms).any() or
                    (log.confirmation_open_ms >= log.confirmation_close_ms).any() or
                    log.isna().any().any() or (log.level <= 0).any()):
                raise ValueError("Invalid event time or price")
            counts.update(log.groupby(["symbol","timeframe","event"]).size().to_dict())
    for key in keys:
        row = stats.loc[key]
        if row.valid_candles + row.invalid_candles != row.total_candles:
            raise ValueError(key)
        for name in FLAGS[:2]+FLAGS[8:]:
            if counts.pop((*key,name), 0) != row[name+"_count"]:
                raise ValueError((*key,name))
    if counts:
        raise ValueError("Unexpected event keys")
    return stats


def independent(block, code, cutoff, previous):
    """Check invariants directly on stored values without using the state machine."""
    f = block.to_pandas()
    t, end, ok = timestamps(f, code, cutoff)
    for key in INPUTS[2:]:
        ok &= np.isfinite(f[key].to_numpy())
    ok &= ((f.volume > 0) & (f.low > 0) & (f.high > f.low) &
           (f.high >= np.maximum(f.open, f.close)) &
           (f.low <= np.minimum(f.open, f.close))).to_numpy()
    ok &= ~(t <= np.r_[previous.get("open", np.nan), t[:-1]])
    prev_end = np.r_[previous.get("end", np.nan), end[:-1]]
    linked = ok & (t == prev_end+1) & np.r_[previous.get("valid",False),ok[:-1]]
    previous.update(open=t[-1], end=end[-1], valid=ok[-1])
    result = f[list(COLUMNS)]
    if result.loc[~ok].notna().any().any():
        raise ValueError("Structure present on invalid candle")
    for side in ("high","low"):
        prices = np.r_[previous.get(side, np.full(3,np.nan)), f[side].to_numpy()]
        previous[side] = prices[-3:].copy()
        pivot = result["swing_"+side].to_numpy(dtype=bool, na_value=False)
        confirmed = result["last_swing_"+side].to_numpy()
        if not np.array_equal(confirmed[pivot],prices[:-3][pivot]):
            raise ValueError("Wrong pivot price or confirmation delay")
        if not np.allclose(result["distance_swing_"+side],100*(f.close/confirmed-1),equal_nan=True):
            raise ValueError("Wrong distance")
    for name in ("bos","choch"):
        age = result["bars_since_"+name].to_numpy(dtype="int64",na_value=-1)
        hit = (result["bullish_"+name].fillna(0) + result["bearish_"+name].fillna(0)).to_numpy()
        prior = np.r_[previous.get(name,-1),age[:-1]]
        expected_age = np.where(hit==1,0,np.where(linked & (prior>=0), prior+1,-1))
        if not np.array_equal(age,expected_age):
            raise ValueError("Event age mismatch")
        previous[name] = age[-1]
    return result, ok


def verify(invariants=False):
    report = check_reports(STATS, EVENTS, KEYS)
    cutoff = time.time_ns()//1_000_000
    for key in KEYS:
        pair, code = key
        stats = Statistics(pair, code)
        csv = target(pair, code, ".csv")
        sample = pd.read_csv(csv, dtype=DTYPES)
        check_names(list(sample.columns))
        bars = pd.read_csv(csv, usecols=INPUTS, engine="pyarrow")
        pd.testing.assert_frame_equal(sample[list(COLUMNS)], market_structure(bars, code, as_of_ms=cutoff),
                                      rtol=1e-12, atol=1e-14)
        stream = StructureStream(code, as_of_ms=cutoff)
        previous = {}
        with pq.ParquetFile(target(pair,code,".parquet")) as pf:
            check_names(pf.schema_arrow.names)
            for batch in pf.iter_batches(160000, columns=INPUTS+list(COLUMNS)):
                if invariants:
                    expected, valid = independent(batch, code, cutoff, previous)
                else:
                    expected = stream.update(batch.select(INPUTS).to_pandas())
                    valid = stream.valid
                    for name in COLUMNS:
                        if not batch.column(name).equals(pa.array(expected[name])):
                            raise ValueError((*key, name))
                stats.add(expected, valid)
                if not expected.trend_strength.dropna().between(0,1).all():
                    raise ValueError("Unbounded strength")
                if (expected[list(FLAGS[8:])].to_numpy(dtype=np.int8, na_value=0).sum(axis=1) > 1).any():
                    raise ValueError("Conflicting events")
        for col, value in stats.record().items():
            if col not in ("symbol","timeframe"):
                actual = report.loc[key,col]
                if not ((value is None and pd.isna(actual)) or
                        (value is not None and np.isclose(value, actual, rtol=1e-12, atol=1e-12))):
                    raise ValueError((*key,col))
        print(*key, stats.n, flush=True)
    print("Verified", len(report), "datasets", report.total_candles.sum(), "candles")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--invariants", action="store_true", help="Use independent vectorized checks instead of full replay")
    verify(parser.parse_args().invariants)

