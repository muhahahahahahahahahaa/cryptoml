"""Check actual feature timestamps against the archive manifest before migration."""
import json
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import numpy as np

from analysis.candlestick import timestamps
from collectors.historical import DATA, PAIRS, CANDLE_LIMITS

REPORTS = DATA.parent / "reports"
KEYS = [(p, i) for p in PAIRS for i in CANDLE_LIMITS]


def target(pair, interval, suffix):
    return DATA / "features" / pair / (("1mo" if interval == "1M" else interval) + suffix)


def report(rows, name):
    REPORTS.mkdir(exist_ok=True)
    path = REPORTS / name
    tmp = path.with_suffix(".csv.tmp")
    pd.DataFrame(rows).to_csv(tmp, index=False)
    tmp.replace(path)


def audit():
    history = json.loads((DATA / "history.json").read_text())
    events, totals = [], []
    now = time.time_ns() // 1_000_000
    for pair, code in KEYS:
        item = history[pair+"/"+code]
        path = target(pair, code, ".parquet")
        frame = pq.read_table(path, columns=["open_time","close_time"]).to_pandas()
        t, end, ok = timestamps(frame, code, now)
        ix = np.flatnonzero(t[1:] != end[:-1]+1)+1
        found = [dict(start=int(end[i-1])+1, end=int(t[i])-1) for i in ix]
        if (found != item["gaps"] or len(frame) != item["rows"] or
                t[0] != item["first"] or end[-1] != item["last"]):
            raise ValueError(f"{pair}/{code}: history.json mismatch")
        events.extend(dict(symbol=pair, timeframe=code, **gap) for gap in found)
        totals.append(dict(symbol=pair, timeframe=code, rows=len(frame), breaks=len(ix),
                           invalid_time=int((~ok).sum())))
    report(events, "timestamp_discrepancies.csv")
    report(totals, "timestamp_audit.csv")
    print("Verified", len(totals), "datasets,", len(events), "timestamp breaks,",
          sum(x["invalid_time"] for x in totals), "invalid bars", flush=True)


if __name__ == "__main__":
    audit()

