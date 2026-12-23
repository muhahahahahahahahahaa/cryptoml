# USD-M research snapshot

Run from the project root in PowerShell. These commands use existing verified files offline.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.resume_futures_features --pilot BTCUSDT
.\backend\.venv\Scripts\python.exe -m collectors.resume_futures_features --pilot 1000SHIBUSDT
.\backend\.venv\Scripts\python.exe -m collectors.resume_futures_features
.\backend\.venv\Scripts\python.exe -m collectors.verify_futures_features
```

The optional `--csv` flag also exports enriched CSV alongside Parquet. Keep export mode consistent. Old optional CSV files may remain after a Parquet-only run. Only use products listed in the current checkpoint. Run one writer at a time. Rebuild reports with the full command.

## Products and clocks

Under `data/futures/v2`, features and quality contain 15m, 30m, 1h and 4h files per contract. Quality retains exclusions. For complete 15m bars, mtf carries 124 + 72 fields, chart_patterns adds 30 and volume adds 40 (the latter two files also have time keys). Research preserves the Spot 266-field schema in native Futures units. It uses Futures V2 Pipeline, MTFStream, ChartStream and the advanced volume kernels with independent state, Futures taker volume and 1,440 actual minute bars for the 64-bin profile. The profile is an OHLCV approximation. See [volume](advanced_volume.md) and [quality](data_quality.md). Research_enriched appends 50 numeric fields in FIELDS order. Spot contributes only to comparisons, diagnostics and schema validation.

Each row represents D = inclusive close + 1 ms UTC. MTF uses the last closed interval by D. Mark, index and premium require the closing minute ending D − 1 ms. Spot requires a valid matching V2 15m close at D − 1 ms. Metrics require the 5m observation at D − 5 minutes. All require availability ≤ D. Historical clocks follow [collection policy](futures.md), not measured receipt latency. The alignment files store event and availability clocks, per-source segment IDs, stale flags and source values. −1 denotes unavailable auxiliary audit keys. Missing feature values stay null. A rejected outdated or delayed candidate cannot substitute for a missing exact observation. Invalid observations and source segment changes restart dependent histories. Futures price gaps restart bar windows. Funding has its own event clock.

The separate quality eligibility file marks valid technical rows, the subsets having settled funding or OI respectively, and the subset with all 50 added features. No mask requires sparse technical events to be present. No early period is removed for missing metrics.

## Experimental definitions

Configure analysis.futures_features.Config in the collector before building. Window suffixes identify default slots. All changes below are first differences unless specified. A zero divisor or undefined statistic yields NA. For reference windows, z = (current − prior mean) / prior population standard deviation. Percentile = 100 × (prior lower count + half the prior tied count) / window. Both exclude the current value.

* **OI (12)**. Use reported outstanding native quantity and reported quote value. Change over n = 1, 4, 16, 96 consecutive bars is 100 × (current − prior) / prior. Use 20 and 96 prior observations for z. Momentum is the one-bar quantity difference and acceleration its difference. Divide OI by native Futures base volume. Regime is sign(price change) times 1 for increasing OI or 2 for decreasing OI, zero when either is flat. This describes observed changes only.
* **Funding (8)**. Use the latest available distinct settlement, its raw decimal rate, elapsed minutes, rate difference, inclusive means over 3 and 9 events, prior 30-event z and 90-event percentile. Sum released rates in (D − 24h, D] only with continuous history covering the left edge. Same-time duplicates keep the first source record. Compare the elapsed interval to the newly observed event's reported interval with 60 seconds tolerance. When unavailable, break on gaps over 12h. Reject rates older than 12h. This configurable cap cannot detect every missing short-interval event. No future schedule is inferred.
* **Ratios (10)**. Global net-long/net-short account count G, top trader account ratio A and top trader long/short position ratio P are dimensionless. Top cohorts use the top 20% by margin balance. Preserve each level and difference, global 96-bar z, A − G, P − A and imbalance (G − 1)/(G + 1). See [Binance USD-M market data definitions](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data).
* **Basis and premium (12)**. For multiplier m divide Futures close, mark and index by m and multiply native quantities by m. m = 1000 for [1000SHIBUSDT](https://www.binance.com/en/support/announcement/detail/fa934b93fea6494fb7361d45ca7cc98a), otherwise 1. With normalized close F and actual Spot S, basis = F − S. Basis percent = 100 × basis / S, followed by its difference in percentage points, 96-bar z and percentile. Report normalized mark and index, mark minus index, and 100 × spread / index. Preserve signed premium index, its change and 96-bar z.
* **Taker and comparisons (8)**. Report the provider's taker buy/sell ratio, change and 96-bar z. Use synchronous fractional returns x/current_previous − 1 on each venue. Report Futures minus Spot return, Futures / Spot USDT turnover, and Futures minus Spot flow where flow is sum(2 × taker buys − volume) / sum(volume) over the latest 20 bars in underlying units. This cancels CVD offsets. Use Pearson correlation of 96 paired returns and Futures / Spot return standard deviation over 96 returns, including the current return.

## Recovery and interpretation

Process one contract at a time with projected minute arrays and 32,768-row technical batches. Incremental streams carry kernel state and enriched history overlap. Settlement and source alignment is computed once per snapshot. Disk restart is at verified contract boundaries. Changed inputs require replay of the affected contract. Checkpoints bind source manifests, Spot references, configuration, module hashes and output hashes. Stage files before per-file atomic replacement with rollback on handled failures. A process interruption during publication requires rechecking the checkpoint. Reports publish separately after all contracts pass.

CSV statistics use population standard deviation and UTC decision times. Coverage counts initial unavailable history, subsequent missing/invalid input rows, warmup and optional event fields. Stale counts overlap source exclusions and include delayed candidates. For inherited technical indicators, warmup is empirical leading NA per segment and optional event classification is by field family. These are estimates. Other undefined rows include zero variance and undefined ratios. Source breaks between observations can cause new warmup without a missing decision row. Redundancy reports pairwise complete Pearson correlations among the 50 fields. Offline plots thin actual samples by row position and never interpolate. The alignment audit is the full-resolution evidence. No probabilities, execution assumptions or trading performance are inferred.
