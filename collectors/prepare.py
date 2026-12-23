import json
from pathlib import Path

import pandas as pd

from analysis.indicators import indicators
from collectors.pattern_features import publish_base

FIELDS = ["open_time", "open", "high", "low", "close", "volume", "close_time",
          "quote_asset_volume", "number_of_trades", "taker_buy_volume"]


def prepare(root: Path, stem: Path, rows: list, save_raw: bool):
    frame = pd.DataFrame([row[:10] for row in rows], columns=FIELDS).apply(pd.to_numeric)
    if frame.empty or frame.isna().any().any():
        raise ValueError("Empty or incomplete candle data")
    if not frame.open_time.is_monotonic_increasing or frame.open_time.duplicated().any():
        raise ValueError("Unsorted or duplicate timestamps")
    if ((frame.close_time < frame.open_time) |
            (frame.high < frame[["open", "close"]].max(axis=1)) |
            (frame.low > frame[["open", "close"]].min(axis=1)) |
            (frame.volume < 0)).any():
        raise ValueError("Invalid candle")
    features = indicators(frame)
    outputs = {"processed": frame, "features": features}
    if save_raw:
        outputs["raw"] = None
    for folder, table in outputs.items():
        path = (root / folder / stem).with_suffix(".json" if table is None else ".csv")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        if table is None:
            tmp.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf8")
        else:
            table.to_csv(tmp, index=False)
        if folder == "features":
            publish_base(tmp, path)
        else:
            tmp.replace(path)
