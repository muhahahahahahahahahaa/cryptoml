"""Build full Parquet histories from verified local archives, one pair at a time."""
import argparse
import gc
import json
import time

import pandas as pd
import pyarrow.parquet as pq

from analysis.indicators import indicators
from collectors.pattern_features import publish_base
from analysis.support_resistance import TOTAL
from collectors.archive import CACHE, months
from collectors.historical import DATA, CANDLE_LIMITS, PAIRS
from collectors.prepare import FIELDS


def read_month(path):
    frame = pd.read_csv(path, header=None, usecols=range(10), names=FIELDS,
                        dtype={key: "float64" for key in FIELDS if key not in
                               ("open_time", "close_time", "number_of_trades")})
    for key in ("open_time", "close_time"):
        mask = frame[key] > 10**14
        if mask.any():
            frame.loc[mask, key] = frame.loc[mask, key] // 1000
    return frame


def save(table, path, *, patterns=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".partial")
    table.to_parquet(tmp, compression="zstd", index=False, row_group_size=100000,
                     use_dictionary=False)
    meta = pq.read_metadata(tmp)
    if meta.num_rows != len(table) or meta.num_columns != len(table.columns):
        raise ValueError("Invalid Parquet output")
    if patterns:
        publish_base(tmp, path)
    else:
        tmp.replace(path)


def build(pair, interval):
    slug = "1mo" if interval == "1M" else interval
    folder = CACHE / pair / slug
    tail = json.loads((folder / "tail.json").read_text())
    end = pd.Timestamp(tail["cutoff"], unit="ms", tz="UTC")
    files = []
    if interval not in ("1d", "1w", "1M"):
        first = json.loads((CACHE / pair / "1mo/tail.json").read_text())["rows"][0][0]
        start = pd.Timestamp(first, unit="ms", tz="UTC")
        files = [folder / f"{pair}-{interval}-{m}.zip" for m in months(start, end)]
        for path in files:
            if not path.exists():
                raise FileNotFoundError(str(path))
    recent = pd.DataFrame([row[:10] for row in tail["rows"]], columns=FIELDS).apply(pd.to_numeric)
    parts = [read_month(path) for path in files]
    recovered = folder / "gaps.json"
    if recovered.exists():
        extra = json.loads(recovered.read_text())
        if extra:
            parts.append(pd.DataFrame([r[:10] for r in extra], columns=FIELDS).apply(pd.to_numeric))
    if not recent.empty:
        parts.append(recent)
    frame = pd.concat(parts, ignore_index=True)
    del parts
    if not frame.open_time.is_monotonic_increasing:
        frame = frame.sort_values("open_time", ignore_index=True)
    invalid = ((frame.close_time >= tail["cutoff"]) | (frame.open_time > frame.close_time) |
               (frame.high < frame.open) | (frame.high < frame.close) |
               (frame.low > frame.open) | (frame.low > frame.close) | (frame.volume < 0) |
               frame.isna().any(axis=1) | frame.open_time.duplicated(keep="last"))
    rejected = frame.loc[invalid, ["open_time", "close_time"]].values.tolist()
    if rejected:
        print(pair, interval, "excluded", len(rejected), rejected[:3], flush=True)
        frame = frame.loc[~invalid].reset_index(drop=True)
    gaps = frame.open_time - frame.close_time.shift(1) - 1
    dates = [dict(start=int(frame.close_time.iloc[i-1])+1, end=int(frame.open_time.iloc[i])-1)
             for i in frame.index[gaps != 0] if i]
    del gaps
    dest = DATA / "features" / pair / (slug + ".parquet")
    save(frame, DATA / "processed" / pair / dest.name)
    features = indicators(frame)
    if features.shape[1] != 49 or features.ema_20.iloc[-1:].isna().any():
        raise ValueError("Incomplete features")
    save(features, dest, patterns=True)
    return dict(pair=pair, interval=interval, rows=len(frame), first=int(frame.open_time.iloc[0]),
                last=int(frame.close_time.iloc[-1]), cutoff=tail["cutoff"], gaps=dates, rejected=rejected)


def main(wait):
    report = DATA / "history.json"
    summary = json.loads(report.read_text()) if report.exists() else {}
    pending = [(p, i) for i in reversed(CANDLE_LIMITS) for p in PAIRS]
    deadline = time.monotonic() + wait
    while pending:
        for pair, interval in pending.copy():
            key = pair + "/" + interval
            try:
                slug = "1mo" if interval == "1M" else interval
                tail = CACHE / pair / slug / "tail.json"
                dest = DATA / "features" / pair / (slug + ".parquet")
                gaps = tail.with_name("gaps.json")
                has_updates = (gaps.exists() and gaps.stat().st_size > 2 and
                               (not dest.exists() or gaps.stat().st_mtime > dest.stat().st_mtime))
                if (not has_updates and key in summary and dest.exists() and
                        dest.stat().st_mtime > tail.stat().st_mtime and
                        pq.read_metadata(dest).num_columns == TOTAL and
                        (DATA / "processed" / pair / dest.name).exists()):
                    pending.remove((pair, interval))
                    continue
                item = build(pair, interval)
            except FileNotFoundError:
                if time.monotonic() > deadline:
                    raise
                continue
            summary[key] = item
            tmp = report.with_suffix(".tmp")
            tmp.write_text(json.dumps(summary, indent=2))
            tmp.replace(report)
            pending.remove((pair, interval))
            print(key, item["rows"], "gaps", len(item["gaps"]), flush=True)
            gc.collect()
        if pending:
            time.sleep(12)
    print("Total", sum(item["rows"] for item in summary.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wait", type=int, default=0, help="Seconds to wait for missing files")
    main(parser.parse_args().wait)

