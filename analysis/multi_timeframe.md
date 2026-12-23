# Closed 15m research snapshots

Run from the repository root using PowerShell.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.resume_mtf --pilot
.\backend\.venv\Scripts\python.exe -m collectors.resume_mtf
.\backend\.venv\Scripts\python.exe -m collectors.verify_mtf
```

The pilot stages and verifies BTCUSDT then removes the trial files. The third command builds or resumes all seven Spot symbols. The last checks the published files without rebuilding. No downloads. Inputs are full Parquet files in data/features/{symbol}. Outputs in data/mtf/spot/{symbol}/15m.{parquet,csv} preserve row order and all first 124 fields. FEATURES in multi_timeframe.py defines the next 20 fields repeated under tf30m_, tf1h_, tf4h_. COMBINED defines the final 12. The 5m and 1m series are reserved for refinement and execution research.

## Time and identity

Use one Feed per venue, market, symbol and timeframe. Check embedded identity tags where present. Untagged files rely on correct placement. The usdm reader uses data/features/usdm exclusively. Real Futures data requires separate verified contract mappings and multipliers before use. The batch publisher processes Spot only.

UTC epoch seconds, milliseconds, microseconds, nanoseconds and datetime inputs convert to milliseconds. Inclusive close becomes exclusive end E by adding one millisecond after conversion (a whole-second final timestamp includes its last 999 ms). Receipt rounds upward. Availability A = max(E + configured latency, observed available_time when supplied). Missing receipt in a supplied field excludes the candle. Decision D is base availability. Historical files assume zero latency without measured receipts.

For duration H, backward search finds the last end at or before D. Require E = floor(D/H) × H and A ≤ D. A delayed, invalid or absent expected candle leaves that entire context null. At 10:15 UTC with zero delays the 30m, 1h and 4h ends are 10:00, 10:00 and 08:00. A valid base after a gap requires source ends at least as recent as that base end. Invalid bases retain the original row with all additions missing and exclude source ends through that boundary. Existing indicator histories are imported unchanged and may retain pre-gap observations.

In reports/mtf_alignment_audit.parquet each row records the decision and matched end and availability times. BOS and CHoCH remain snapshots. Count a flag once using new_source and the venue, market, symbol, timeframe and source end key. Coverage counts matched timestamps even if indicators are warming up. mtf_statistics.csv and mtf_data_quality.csv count missing contexts over valid bases, valid alignment with at least one match and full coverage with three. Processing seconds measure generation per symbol and peak MiB is the process high-water mark sampled after generation.

## Research defaults and formulas

Set CONFIG in collectors/mtf_features.py or pass MTFConfig to align or MTFStream. Order is 15m, 30m, 1h, 4h. Latencies are nonnegative integer milliseconds. Weights default to (0.20, 0.25, 0.35, 0.20). These hypotheses require validation.

- For market_trend t in {−1,0,+1}, valid_count counts available trends. Bearish, neutral and bullish counts partition that set. Trend score = Σ(w t) / Σw over that set, bounded to [−1,1] and missing for zero denominator. It carries no probability interpretation.
- With two or more trends, alignment is +1 for unanimous bullish, −1 for unanimous bearish, otherwise 0. Conflict is 1 iff both signs occur. Both fields are missing below two trends. Reports distinguish all-neutral from mixed.
- RSI and ADX means independently average finite observations, missing for empty sets. Volume confirmation requires at least two finite volume ratios and returns 1 iff at least two reach the threshold (default 1.0).
- For each side, form intervals [center − width/2, center + width/2] from positive level 1 and its zone width. Missing or negative width gives a point. Radius R = 0.25 × valid positive 15m ATR(14). Confluence is 1 iff some distinct timeframe pair has interval gap ≤ R and the current 15m close is within R of both intervals. Otherwise 0. Missing ATR or fewer than two levels gives NA. Source distances and near flags retain their original reference price.

## Incremental processing and recovery

Call MTFStream.set_sources with updated snapshots including still-eligible closes, then update with successive chronological closed 15m blocks. Keep one stream per identity. Replay from the beginning for historical corrections. Batch processing uses 32,768 base rows and projected higher columns. Restart the build command after interruption. reports/.mtf-progress.json tracks completed symbols. Source SHA-256, configuration, identity, version, staged digests and verification gate reuse. Bump VERSION when changing semantics. Successful runs publish a manifest and clear the journal. A fresh batch rebuilds derived files. Run verification after upstream changes before consuming results. Replacement is atomic per file with rollback on caught publication errors. Avoid concurrent writers or readers during publication.

## Flat candle investigation

reports/zero_range_analysis.csv groups 63 input series by symbol, interval and UTC year. Raw high = low overlaps timestamp problems. Primary categories prioritize timestamp errors. Across 38,744,492 rows, 1,044,461 were flat, 1,032,323 primarily flat and 523,604 flat with positive volume. The 888 discontinuities count boundaries separately.

For each valid row count a lost window of length N when the strict valid run is shorter than N but the alternative contiguous run reaches N. Alternatives admit otherwise valid flats with positive volume or all nonnegative volumes. Neither bridges time gaps. Positive-volume flats alone would recover eligibility for 798,869 seven-bar and 1,108,225 fourteen-bar windows. Counting all eligible flats gives 1,196,868 and 1,712,765 respectively. These overlapping counts measure warmup sensitivity, not changed pivots or zones. Existing structure and support/resistance logic stays intact.
