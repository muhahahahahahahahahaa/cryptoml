"""Validate stored candles and indicators without network access."""
import json
from math import isclose
import pandas as pd
from analysis.support_resistance import TOTAL as SR_TOTAL, COLUMNS as SR_COLUMNS
from analysis.market_structure import TOTAL, COLUMNS
from analysis.candlestick import FEATURE_COUNT, PATTERNS, detect_patterns
from collectors.historical import DATA, PAIRS, CANDLE_LIMITS
from collectors.prepare import FIELDS


def verify():
    total = 0
    gaps = []
    for pair in PAIRS:
        for interval in CANDLE_LIMITS:
            name = "1mo" if interval == "1M" else interval
            raw = json.loads((DATA / "raw" / pair / (name + ".json")).read_text())
            frame = pd.read_csv(DATA / "processed" / pair / (name + ".csv"))
            features = pd.read_csv(DATA / "features" / pair / (name + ".csv"), dtype={k:"Int8" for k in PATTERNS})
            assert list(frame.columns) == FIELDS and len(raw) == len(frame) == len(features)
            pd.testing.assert_frame_equal(frame, features[FIELDS])
            assert frame.open_time.is_monotonic_increasing and frame.open_time.is_unique
            assert features.shape[1] == SR_TOTAL and tuple(features.columns[FEATURE_COUNT:]) == COLUMNS + SR_COLUMNS
            original = pd.read_csv(DATA / "features" / pair / (name + ".csv"), engine="pyarrow")
            pd.testing.assert_frame_equal(features[list(PATTERNS)], detect_patterns(original, interval))
            assert features.ema_200.iloc[:199].isna().all()
            assert features.ema_200.iloc[199:].notna().all()
            assert features.distance_ema_200.isna().equals(features.ema_200.isna())
            assert features.supertrend_direction.dropna().isin([-1, 1]).all()
            assert features.ichimoku_span_b.iloc[:77].isna().all()
            assert features.ichimoku_span_b.iloc[77:].notna().all()
            assert isclose(features.return_5.iloc[-1], frame.close.iloc[-1] / frame.close.iloc[-6] - 1, abs_tol=1e-12)
            assert isclose(features.sma_20.iloc[-1], frame.close.tail(20).mean())
            assert isclose(features.vwap_20.iloc[-1],
                           frame.quote_asset_volume.tail(20).sum() / frame.volume.tail(20).sum())
            for key in ["rsi_14", "adx_14", "stoch_k", "stoch_d", "mfi_14"]:
                assert features[key].dropna().between(-1e-8, 100.00000001).all()
            missing = (frame.open_time.iloc[1:].values != frame.close_time.iloc[:-1].values + 1).sum()
            if missing:
                gaps.append((pair, interval, int(missing)))
            total += len(frame)
    print("Verified", len(PAIRS) * len(CANDLE_LIMITS), "datasets,", total, "rows. Gaps:", gaps)


if __name__ == "__main__":
    verify()

