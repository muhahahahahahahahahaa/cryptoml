# Causal market structure

The input is one symbol and one interval in chronological order, using the existing UTC millisecond fields. A row describes the state **after its inclusive close**. No feature is retroactively written on a pivot's origin row. The 20 columns are appended to the 74 original fields. All settings are starting parameters for research. They have not been optimized or validated as trading signals.

## Configuration and boundaries

`StructureConfig(left_bars=3, right_bars=3, atr_period=14, equal_tolerance_atr=0.10, breakout_buffer_atr=0.10, breakout_confirmation="close")` is the default. Windows must be positive. Thresholds are nonnegative multiples of ATR.

The same timestamp validator as the candlestick layer checks alignment, exact duration and close strictly before the evaluation clock. Weeks begin Monday 00:00 UTC. Months begin on the first at 00:00 UTC, including leap February. 1mo filenames mean 1M. The previous inclusive close + 1 ms must equal the current open timestamp. A time gap starts a new segment. Duplicate/backward opens, unfinished candles, malformed timestamps, missing or nonfinite OHLCV, nonpositive volume, nonpositive prices, flat range or a body outside the range produce all-null output and reset state. No filling or reordering is performed. The audit's 888 breaks count adjacent time mismatches, while invalid rows are a separate, overlapping population.

At reset, both levels, both movement votes, both active flags, trend, event ages, ATR and prior price are cleared. An uninterrupted run must contain a whole pivot window before any candidate can be accepted. Raw chunk overlap may include old data but a run-length guard makes those rows ineligible. ATR is local to this layer and never reads the existing atr_14. True range is high − low for the first bar and max(high − low, |high − previous close|, |low − previous close|) thereafter. The first N true ranges are averaged, then the recurrence is ATR += (TR − ATR)/N. The current completed bar is included. Classifications and breaks wait for N bars. Early confirmed pivots remain available for subsequent comparison.

## Exact order on a valid closed bar i

1. Update segment length and ATR. For L left and R right bars the candidate is at i−R. A high matches if it is at least every left high and strictly greater than every right high. A low reverses those comparisons. The rightmost equal extremum wins. An outside bar may confirm both. All inputs are from i or earlier.
2. Test **previously active** levels against the previously known trend, before installing candidates. Each pivot identity is a side and an origin time. A new confirmation replaces the older same-side identity even when the prices match. A break permanently consumes that identity, including in neutral or unknown states. Last confirmed prices stay visible until replaced. The next same-side pivot is a distinct level.
3. With buffer b = breakout_buffer_atr × ATR, a high breaks on close > high level + b and a low on close < low level − b. In optional wick mode use the completed high and low respectively. A bullish trend protects its latest unbroken confirmed low. A bearish trend protects its latest unbroken confirmed high. Each subsequent same-side pivot replaces the protected price if the trend persists. Protection ends on a break, replacement, trend exit or reset. Entry requires an unbroken protective level. Broken levels are never reactivated by trend changes.
4. In a bullish trend, an upside break is bullish BOS and a downside break is bearish CHoCH. Reverse these in a bearish trend. Unknown or neutral trend gives no event. If both levels break, consume both and prioritize the protective CHoCH. At most one directional event is emitted per bar. BOS continues the current trend unless newly confirmed structure changes it. CHoCH clears both movement votes and moves to neutral. A CHoCH by itself cannot force the opposite trend.
5. Install pivots confirmed on i. For each side, delta = newly confirmed price − preceding confirmed price of that side. Without a predecessor or a mature ATR the classification is unavailable. Otherwise delta > tolerance × ATR votes +1, delta < −tolerance × ATR votes −1, and the inclusive band votes 0. High labels are HH, LH, EQH and low labels HL, LL, EQL respectively. Votes persist until replaced, reset or cleared by CHoCH. A pivot confirmed on a CHoCH bar counts as fresh evidence after the break. Pre-break pivot prices can serve as comparison references.
6. Until both sides have comparable evidence trend is NA on startup and neutral after CHoCH. Two +1 votes with active low give bullish, two −1 votes with active high give bearish. Mixed, equal or unprotected states are neutral. Re-evaluate on new confirmations. With no new pivot or CHoCH the trend carries forward. A reversal requires aligned confirmed votes, never only a price crossing.

## Output

| Columns | Meaning |
|---|---|
| swing_high, swing_low | Nullable Int8, 1 only on the confirmation candle |
| higher_high, higher_low, lower_high, lower_low, equal_high, equal_low | Nullable Int8, 1 on the matching comparison. NA until comparable |
| bullish_bos, bearish_bos, bullish_choch, bearish_choch | Nullable Int8 flags. Zero when the detector is ready but no qualifying event occurs |
| market_trend | Signed nullable Int8, +1 bullish, 0 neutral, −1 bearish, NA unknown |
| trend_strength | Within a direction use the weaker of the latest two vote scores. Score = abs(delta)/(abs(delta)+ATR at confirmation). Neutral 0, unknown NA. Dimensionless in [0,1] |
| last_swing_high, last_swing_low | Most recently confirmed prices, including consumed ones |
| distance_swing_high, distance_swing_low | 100 × (close / most recent corresponding price − 1). Positive above the level |
| bars_since_bos, bars_since_choch | Nullable Int64. Zero at event, then elapsed bars in this segment, NA before the first event |

## Streaming

```python
from analysis.market_structure import StructureStream, StructureConfig

stream = StructureStream("15m", StructureConfig())
for block in newly_closed_blocks:
    features, events = stream.update(block, events=True)
```

Keep one stream per symbol and interval. Supply only new finalized rows. Carry state across chunks including ATR, last price, votes, active pivot identities, ages and L+R candidate context. If the process restarts or earlier bars are corrected, replay from the last known reset or from the beginning. Finite overlap alone cannot reproduce the recursive state. For deterministic offline jobs freeze as_of_ms. The updater is an in-memory API. It does not subscribe to live feeds.

## Files and verification

Run `python -m collectors.structure_features --pilot` for BTCUSDT 15m or omit the flag for the 63 datasets. The pilot updates the timestamp audit reports but does not replace feature files or publish structure reports. The migration reads each existing numeric CSV and Parquet separately. CSV is short history and has independent warm-up. The Parquet writer uses 100,000-row batches. A separate 131,072-row replay and read-back compare all 94 fields. CSV copies the original 74 fields literally and checks numeric round-trip. All files are staged before publication, with same-volume hard-link backups and atomic replacement per path. Ordinary publication failures trigger rollback. A sudden machine shutdown is not a transaction across all paths. Avoid concurrent updates.

`reports/market_structure_statistics.csv` summarizes full Parquet history only. Valid includes warm-up, invalid counts rows rejected by the input rules. Trend percentages and strength use only known trend bars. Duration is the mean length in bars of contiguous known-state runs, including neutral, ending on gaps, NA, transitions or dataset end. Unknown denominators are blank.

`reports/market_structure_events.parquet` contains one row per confirmed pivot and one per BOS/CHoCH. pivot_open_ms identifies the pivot's own candle (the broken pivot for breaks). confirmation_open_ms and confirmation_close_ms identify the candle when the event was first knowable. Join by symbol, timeframe and confirmation_open_ms, never by pivot_open_ms for causal features. level is the actual pivot price. Both reports reflect the most recent complete structure migration. Regenerate them after data changes. Run `python -m collectors.verify_structure` for a third replay with 160,000-row batches.


## Verification and recovery

`python -m collectors.verify_structure --invariants` independently checks stored pivot prices against the origin three rows earlier, UTC validity, null rows, distances, counter resets, event conflicts, all per-dataset statistics and log totals. This mode is for the default configuration. Without this option, the verifier replays the complete state machine.

For long runs, `python -m collectors.resume_structure` can start a checkpointed migration and continue the same run after an interruption. It stores completed staging paths and source file signatures in reports/.structure-progress.json. Do not edit that file or change configuration during a run. Keep the dataset directory on a local filesystem supporting hard links. Use one migration process at a time. The standard pilot and full commands do not create checkpoints.
