"""Independently reconcile the published statistics with all full-history flags."""
from collections import Counter

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from analysis.candlestick import PATTERNS
from collectors.pattern_audit import KEYS, REPORTS, target


def verify():
    table = pd.read_csv(REPORTS / "pattern_statistics.csv")
    rows = table.set_index(["symbol", "timeframe", "pattern"])
    if not rows.index.is_unique or len(rows) != len(KEYS)*len(PATTERNS):
        raise ValueError("Unexpected statistics size")
    totals = Counter()
    for symbol, code in KEYS:
        path = target(symbol, code, ".parquet")
        with pq.ParquetFile(path) as pf:
            aggregates = {name: [0, 0, None, None] for name in PATTERNS}
            for batch in pf.iter_batches(131072, columns=["open_time", *PATTERNS]):
                for name, result in aggregates.items():
                    column = batch.column(name)
                    bounds = pc.min_max(column).as_py()
                    if column.type != pa.int8() or (bounds["min"] is not None and
                            (bounds["min"] < 0 or bounds["max"] > 1)):
                        raise ValueError(f"Invalid flags in {path} {name}")
                    result[1] += column.null_count
                    hits = pc.indices_nonzero(column)
                    if len(hits):
                        result[0] += len(hits)
                        times = batch.column("open_time")
                        if result[2] is None:
                            result[2] = times[hits[0].as_py()].as_py()
                        result[3] = times[hits[-1].as_py()].as_py()
            for name, (count, excluded, first, last) in aggregates.items():
                key = symbol, code, name
                record = rows.loc[key]
                valid = pf.metadata.num_rows - excluded
                pct = record.occurrence_percentage
                if (record.occurrence_count != count or record.invalid_or_excluded_windows != excluded
                        or (valid and not abs(pct - 100*count/valid) < 1e-9)
                        or (not valid and pd.notna(pct))):
                    raise ValueError(f"Count mismatch: {key}")
                for value, stamp in ((first, record.first_occurrence), (last, record.last_occurrence)):
                    if value is None:
                        if pd.notna(stamp):
                            raise ValueError(f"Unexpected timestamp: {key}")
                    elif pd.Timestamp(stamp) != pd.Timestamp(value, unit="ms", tz="UTC"):
                        raise ValueError(f"Wrong occurrence time: {key}")
                totals[name] += count
    print(len(rows), "report entries verified,", sum(totals.values()), "occurrences")
    print(dict(totals))


if __name__ == "__main__":
    verify()


