# Candlestick rules

Inputs are chronological Binance Spot bars in UTC Unix milliseconds. A row is labelled on the **last** candle of a formation, after its inclusive close time. The caller can freeze the clock with `as_of_ms`. Output uses nullable Int8. A 1 means detected, a 0 means an eligible window failed the rule, and a blank means there was no valid window. Patterns can overlap. These are geometric definitions, not estimates of prediction accuracy.

## Eligibility

All prices and volume must be finite and positive. The high and low must contain the real body and the range must be positive. Flat or zero-volume bars, missing fields, off-grid times, unfinished candles, wrong durations and repeated or backward opens invalidate the row. The first observation of a duplicate is never retrospectively changed. The next valid candle starts a fresh run. A gap breaks the run even if both individual candles are valid. Shape-only single bars can still be evaluated on the first good row. No bars are synthesized or removed.

UTC fixed intervals start at exact multiples of their duration since 1970-01-01. Weekly bars start Monday at 00:00 UTC. Monthly bars start on the first at 00:00 and end one millisecond before the next calendar month. The filename 1mo denotes Binance 1M. For every interval the previous close plus 1 ms must equal the next open within a multi-bar window.

All reversal patterns require five additional valid candles **before** the first pattern candle. The last context close must exceed the first by more than trend_return × first close for an uptrend, or be below it by more than that amount for a downtrend. Default trend_return is 0. A flat trend matches neither direction. Context never includes a formation candle.

## Geometry and defaults

Use O,H,L,C for price. R = H−L, B = |C−O|, U = H−max(O,C), D = min(O,C)−L. A body is the closed interval between O and C. Up means C > O, down means C < O. Small means B ≤ 0.30R, long means B ≥ 0.55R. A long tail is at least 0.60R and at least 2B. The parameters are fields of `Thresholds`. Pass the same instance to `detect_patterns` or `PatternStream` throughout a dataset.

### Single bars without trend context

| Column | Rule |
|---|---|
| doji | B ≤ 0.10R |
| dragonfly_doji | Doji, U ≤ 0.05R, long lower tail |
| gravestone_doji | Doji, D ≤ 0.05R, long upper tail |
| long_legged_doji | Doji with U and D each ≥ 0.35R |
| bullish_marubozu | Up, B ≥ 0.90R, U and D each ≤ 0.05R |
| bearish_marubozu | Same geometry, down |
| spinning_top | Small non-doji with U and D each ≥ 0.30R |

### Reversals

A lower-tail shape is small, non-doji, with long D and U ≤ 0.15R. An upper-tail shape swaps U and D. Hammer and inverted hammer require a preceding decline. Hanging man and shooting star require a preceding rise. These four accept either candle color.

For all other pairs below the bullish column requires a preceding decline. The bearish column requires a preceding rise and reflects **all** price inequalities, colors and wick directions. A, B and C in this table identify successive bars from oldest to newest. The tolerance q defaults to 0.10.

| Bullish column | Bearish column | Bullish rule |
|---|---|---|
| hammer | hanging_man | Lower-tail shape in both cases |
| inverted_hammer | shooting_star | Upper-tail shape in both cases |
| bullish_engulfing | bearish_engulfing | A down, B up. B body contains A body and is strictly larger |
| bullish_harami | bearish_harami | A long down, B up. B body contained in A body, at most 60% of its length |
| morning_star | evening_star | A long down, B small with body top ≤ close(A)+q·range(A). C long up, open(C) ≤ body top(B)+q·range(A), close(C) above A body midpoint |
| three_white_soldiers | three_black_crows | Three long up bars with upper wicks ≤ 0.15 of each range, strictly increasing closes. B and C open inside the preceding body, edges included |
| piercing_line | dark_cloud_cover | A long down, B up. open(B) ≤ close(A)+q·range(A). B closes strictly between A body midpoint and open(A) |
| tweezer_bottom | tweezer_top | A down, B up, absolute low difference ≤ q·min(range(A),range(B)) |
| three_inside_up | three_inside_down | A and B form the harami geometry above. C up and closes strictly above open(A) |

**24/7 adaptation.** No overnight price gap is required. Engulfing, harami and soldiers/crows accept equality at body edges. Piercing and star patterns replace session gaps with the one-sided bounds above. This allowance concerns prices only. A missing time interval always breaks continuity.

## Usage and updates

```python
from analysis.candlestick import PatternStream, Thresholds

stream = PatternStream("15m", Thresholds(trend_bars=5, tolerance=0.10))
for closed_block in chronological_blocks:
    flags = stream.update(closed_block)
```

One stream per pair and interval. Use only newly closed rows, in order. To resume after a restart, seed with the last trend_bars + 3 previous source bars and discard the seed output. For a correction replay from that context through the affected suffix. The extra predecessor checks for a duplicate open. The stream retains no indicator history. Do not pass partial live candles as permanent updates.

## Local migration and reports

Run from the repository root with the backend virtual environment. No network access is needed.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest analysis.test_candlestick analysis.test_indicators
.\backend\.venv\Scripts\python.exe -m collectors.pattern_features --pilot
.\backend\.venv\Scripts\python.exe -m collectors.pattern_features
.\backend\.venv\Scripts\python.exe -m collectors.verify
.\backend\.venv\Scripts\python.exe -m collectors.verify_history
```

The pilot validates BTCUSDT 15m without publishing. Both modes first compare all observed timestamp breaks with data/history.json. The timestamp audit CSV counts malformed or unfinished bars separately. The discrepancies CSV lists inclusive millisecond bounds between adjacent bars. An overlap has end less than start. The migration streams 100,000 rows at a time and independently checks 131,072-row read-back batches. Existing CSV and Parquet histories have different lengths and are processed separately. The files are staged together before replacement. Replacement is atomic per file, not a filesystem-wide transaction. Avoid concurrent writes.

reports/pattern_statistics.csv covers the 63 full Parquet datasets only. First and last are UTC **open** times of the completing candles. Percentage = 100 × hits / (rows − excluded windows). Undefined percentages and absent occurrence times are empty. Reports describe the last full migration. Rerun it after replacing historical inputs. Short CSV samples have their own warm-up periods.

