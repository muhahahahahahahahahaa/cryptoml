"""Check full Parquet files against the archive manifest and the latest REST bars."""
import json
from math import isclose

import pyarrow.parquet as pq

from analysis.support_resistance import TOTAL as SR_TOTAL, COLUMNS as SR_COLUMNS
from analysis.market_structure import TOTAL, COLUMNS
from analysis.candlestick import FEATURE_COUNT, PATTERNS, INPUTS, detect_patterns
from collectors.archive import CACHE
from collectors.historical import DATA, PAIRS, CANDLE_LIMITS


def verify():
    summary = json.loads((DATA / "history.json").read_text())
    rows = gaps = rejected = 0
    for pair in PAIRS:
        for interval in CANDLE_LIMITS:
            key = pair + "/" + interval
            item = summary[key]
            name = "1mo" if interval == "1M" else interval
            folder = CACHE / pair / name
            tail = json.loads((folder / "tail.json").read_text())
            for stage, count in (("processed", 10), ("features", SR_TOTAL)):
                path = DATA / stage / pair / (name + ".parquet")
                with pq.ParquetFile(path) as pf:
                    assert pf.metadata.num_rows == item["rows"], key
                    assert pf.metadata.num_columns == count, key
                    first = pf.read_row_group(0, columns=["open_time"])[0][0].as_py()
                    group = pf.read_row_group(pf.num_row_groups - 1)
                    last = group.slice(group.num_rows - 1).to_pylist()[0]
                    assert first == item["first"] and last["close_time"] == item["last"], key
                    assert item["last"] < tail["cutoff"] == item["cutoff"], key
                    if tail["rows"]:
                        assert last["close_time"] == tail["rows"][-1][6], key
                        assert isclose(last["close"], float(tail["rows"][-1][4])), key
                    if stage == "features":
                        assert tuple(pf.schema_arrow.names[49:FEATURE_COUNT]) == PATTERNS, key
                        assert tuple(pf.schema_arrow.names[FEATURE_COUNT:]) == COLUMNS + SR_COLUMNS, key
                        n = min(32, group.num_rows)
                        sample = group.slice(group.num_rows-n).select(INPUTS + list(PATTERNS)).to_pandas()
                        expected = detect_patterns(sample, interval)
                        for name in PATTERNS:
                            assert str(sample[name].dtype) == "Int8", (key, name)
                            assert expected[name].iloc[8:].equals(sample[name].iloc[8:]), (key, name)
                        for col, period in (("ema_50", 50), ("ema_100", 100), ("ema_200", 200),
                                            ("distance_ema_200", 200), ("ichimoku_span_b", 78)):
                            assert (last[col] is not None) == (item["rows"] >= period), (key, col)
                        assert last["supertrend_direction"] in (-1, 1), key
                        assert isclose(last["volume_delta"], 2*last["taker_buy_volume"]-last["volume"]), key
                        assert last["historical_volatility_20"] >= 0, key
                    else:
                        assert all(v is not None for v in last.values()), key
            if item["gaps"]:
                assert (folder / "gaps.json").exists(), key
            rows += item["rows"]
            gaps += len(item["gaps"])
            rejected += len(item.get("rejected", []))
    print("Verified", len(summary), "datasets,", rows, "candles,", gaps, "timestamp breaks,", rejected, "excluded rows")


if __name__ == "__main__":
    verify()

