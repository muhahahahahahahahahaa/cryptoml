# Version 2 · causal quality and resets

This is a separate Binance Spot research build. No application, collector or training default points to v2. The input contract is one sorted historical feed per market, symbol and interval with UTC millisecond timestamps and inclusive closes. The first ten fields are copied exactly. File placement supplies instrument identity for untagged data. Gate checks supplied identity tags. Never reuse coverage, streams or checkpoints across identities. Futures ingestion and mapping remain unverified.

## Running from the project root

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.rebuild_features_v2 --pilot BTCUSDT
.\backend\.venv\Scripts\python.exe -m collectors.rebuild_features_v2 --pilot DOGEUSDT
.\backend\.venv\Scripts\python.exe -m collectors.rebuild_features_v2
.\backend\.venv\Scripts\python.exe -m collectors.verify_features_v2
```

The pilot builds the four chart intervals with independent minute coverage. Its reports include the symbol suffix. The full run covers nine intervals including 1mo (calendar month). Use --csv to export 15m research CSV. Parquet is authoritative. Default continuity and optional --policy strict use the same v2 destinations. A policy change rebuilds them. Use a separate working copy to retain both full runs. For strict validation call verify("strict") from collectors.verify_features_v2. Standard reports already compare strict and continuity eligibility.

Under data/v2, features/{symbol} holds 124 fields and quality/{symbol} contains the row audit. chart_patterns/spot has 30 chart fields plus two timestamps and events/{symbol} stores lifecycle events. mtf/spot, alignment/spot and research/spot contain the 196-field snapshots, decision audits and 226-field research rows. Original data remains separate. Read only completed, verified builds. Use a single writer.

## Gate and segmentation

Each rule is recorded independently. Check finite raw fields, positive prices with the body inside the range, nonnegative base and quote volume, taker volume within base volume, nonnegative integral trade count, matching zero trade/base/quote activity and no nonflat zero-volume bar. Reject unclosed, malformed, off-grid, repeated or non-increasing observations. First observation wins causally. Track duplicate opens separately from repeated minute buckets. Weekly bars start Monday UTC and monthly bars use the next calendar month. A later open beyond the previous scheduled boundary marks a missing interval. This differs from the older count of all adjacency mismatches including malformed closing times.

Require one passing minute for every minute of a higher candle in [open, end). Count only minute opens inside that candle by binary search over the sorted valid minute index. Unknown coverage at file edges is conservatively incomplete. No repair, interpolation or synthetic candles. A gap starts a new segment on the next valid observation. Corrupt or excluded rows keep their raw data, segment −1 and null derived fields. Key segment numbers with market, instrument and timeframe. Never combine rows across segments.

Continuity admits consistent flat candles including zero activity at a single price. Strict excludes all flats and also uses strict minute coverage when explicitly rebuilt. The side-by-side strict counts in a continuity run use the same coverage mask as continuity to isolate the local flat decision. Existing candlestick, structure, zone, MTF and chart eligibility checks still require positive range and volume. They may clear their own state independently. V2 injects a missing volume only into the temporary calculation view for rejected rows. Stored raw values never change. Chart thresholds, stable pivot-based IDs, confirmation timing and MTF availability rules stay as documented in their respective modules.

## Indicator contract

A bounded 80-bar ring and 19 numeric state entries carry exact rolling and recursive history. Reset counts and recursive state at each segment start. Read ring values only when the new segment has sufficient observations. All windows are trailing.

- SMA and Bollinger use 20 closes, population standard deviation and bands at two deviations. EMA periods 20, 50, 100 and 200 seed at first close and publish after their periods. Distance uses 100 × (close / EMA200 − 1).
- Wilder averages start at the arithmetic mean of the first period. RSI uses 14 changes and returns 50 for all-zero movement. ATR uses 14 true ranges with first range high minus low. ATR percent divides by current close. ADX uses 14 directional changes, zero DX for zero movement, then 14 DX observations, first published bar 28.
- MACD uses EMA12 minus EMA26 and a nine-observation signal seeded by the first available MACD. Signal and histogram begin at bar 34. Supertrend starts bearish at bar 10 using Wilder ATR10 and multiplier 3 with recursive band clamps.
- Stochastic K requires 14 bars and positive spread. D needs three available K values. Ichimoku uses 9/26 midpoints with cloud A and 52-bar midpoint B delayed 26 bars.
- VWAP20 uses quote over base volume. CMF20 gives flat bars neutral contribution. CCI20 uses typical price and 0.015 times mean absolute deviation. MFI uses 14 signed typical-price changes beginning on bar 15. Zero denominators yield NA. Volume delta is twice taker buys minus volume. Buy and sell pressure divide by positive volume. Relative volume uses 20 prior volumes.
- OBV starts at zero and adds current volume times sign of close change. Equal prices add zero. Report initial offsets separately from changes in offsets between successive valid rows. Compare increments with absolute tolerance 1e−5 and relative tolerance 1e−12 on offsets.
- One- and five-step returns require two and six contiguous bars. Body and wicks are local. Historical volatility uses sample deviation of 20 log returns (bar 21).

## Reports and verification

The six CSV reports in reports/ are grouped by symbol and timeframe. gap_policy_comparison and v2_feature_quality share gate counts, legacy SR eligibility, non-null first levels, EMA200 warmup among accepted bars and missing percent of all 114 derived fields. flat_candle_policy isolates eligibility changes. indicator_reset_impact covers 39 outputs. Changed includes null transitions and numeric differences above rtol 1e−10, atol 1e−14. Mean absolute differences use paired finite values. Relative differences exclude zero reference values. Direct two-pass rolling deviations can differ from pandas rolling arithmetic at low precision, especially on narrow bands. Counts alone do not quantify error. v2_pattern_comparison sums positive flags by type, including overlapping events. v2_mtf_coverage compares 15m snapshots with all three higher contexts over eligible MTF bases.

Build-time checks compare original Arrow raw fields, quarantine nulls, restart values, chart confirmations, joins and MTF replay in different batches. Verification after publication hashes inputs and outputs and checks report group coverage. Checkpoints include source hashes, configuration, code fingerprint and output hashes. Replacement and rollback operate per dataset. A historical edit invalidates affected feeds. Pipeline.update supports append-only in-memory batches with state and a fixed cutoff and coverage snapshot. Refresh the cutoff and minute index for a later closed batch. Resume restarts interrupted feeds and reuses completed feeds. Rebuild after source changes. Duplicate history and the minute index scale with timestamps. Indicator buffers are bounded. No automatic promotion.

