"""Recompute feature files from local processed data. No network or raw edits."""
import gc
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq

from analysis.indicators import indicators
from collectors.pattern_features import publish_base
from collectors.historical import DATA


def refresh(path: Path):
    dest = DATA / "features" / path.relative_to(DATA / "processed")
    dest.parent.mkdir(parents=True, exist_ok=True)
    csv = path.suffix == ".csv"
    frame = pd.read_csv(path) if csv else pd.read_parquet(path)
    features = indicators(frame)
    if features.shape != (len(frame), 49):
        raise ValueError(f"Unexpected schema: {path}")
    tmp = dest.with_suffix(dest.suffix + ".partial")
    if csv:
        features.to_csv(tmp, index=False)
    else:
        features.to_parquet(tmp, index=False, compression="zstd", use_dictionary=False,
                            row_group_size=100000)
        if pq.read_metadata(tmp).num_rows != len(frame):
            raise ValueError(f"Row count mismatch: {path}")
    publish_base(tmp, dest)
    print(path.parent.name, path.name, len(frame), flush=True)


if __name__ == "__main__":
    for suffix in ("csv", "parquet"):
        for path in sorted((DATA / "processed").glob("*/*." + suffix), key=lambda p: p.stat().st_size):
            refresh(path)
            gc.collect()
