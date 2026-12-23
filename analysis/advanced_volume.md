# Advanced Volume · Binance Spot research

Only verified V2 continuity inputs are supported. No live consumers are redirected. From the repository root use the existing PowerShell environment.

```powershell
.\backend\.venv\Scripts\python.exe -m collectors.verify_features_v2
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.resume_volume --pilot BTCUSDT
.\backend\.venv\Scripts\python.exe -m collectors.resume_volume --pilot DOGEUSDT
.\backend\.venv\Scripts\python.exe -m collectors.resume_volume --research-version v2
.\backend\.venv\Scripts\python.exe -m collectors.verify_volume
```

Add --csv to the build for optional full 15m research CSV. Parquet is authoritative. Use one writer. The default VolumeConfig in collectors/volume_features.py selects v2. Unsupported versions fail closed. Do not treat older CSV exports as current after a subsequent Parquet-only run.

Under data/v2, volume/spot/{symbol}/{tf}.parquet has two UTC millisecond keys and 40 fields. research_volume/spot/{symbol}/15m.parquet retains the original 226 fields followed by those 40. The other intervals remain separate. There is no new MTF join. V2's dependency fingerprint excludes the downstream advanced_volume.py. The precise fingerprint of the dependency-filter edit maps to the pre-edit build hash in collectors/v2_compat.py. Any subsequent rebuild script content change yields a different fingerprint.

## Clocks and state

Only closed candles passing the v2 gate are available. Historical availability assumes zero publication delay. Read the exact same instrument's quality file, check time keys, exclude incomplete aggregates, and reset cumulative values and trailing references on a changed segment, invalid observation or time gap. Keep valid flat candles. Missing or undefined results are null. A true zero remains zero. Binary features use nullable Int8.

VolumeStream.update consumes consecutive batches from one symbol and interval. Supply the same instrument's chronological minute_index for each batch including at least the complete trailing window at the first decision and through the last decision. The caller must supply verified completed V2 inputs and matching identity. Later minutes are ignored by backward search. The collector keeps a projected minute index for one symbol, bounded rolling state and one interval of reporting data. Append-only stream state works across chunks in memory. Historical corrections require replay. Disk checkpoints resume at complete feeds. A partial feed restarts. Configuration, schema version, row count, source hashes, implementation fingerprints and output digests gate reuse. Staged outputs are replayed at a different batch size before atomic per-file replacement with rollback. The verification command checks lineage, stored fingerprints and report coverage without rebuilding.

## Approximate profile (12 fields)

At each decision use the 1,440 completed minutes ending at that inclusive close, requiring the exact endpoints and one uninterrupted valid minute segment. A profile can be absent even when the target candle is valid. Recompute 64 equal-width price bins over this window's lowest low to highest high. For each positive-range minute put V × overlap length / (high − low) into each touched bin. Positive-volume flat candles go into the containing bin, with internal boundary ties to the right and the maximum in the last bin. Zero volume adds nothing. For constant prices use one occupied bin at that price. An all-zero window has no levels. Require absolute allocation error ≤ 1e−8 + 1e−10 × total base volume.

- vp_poc is the center of the heaviest bin, lowest price wins ties. Expand contiguously from it toward the heavier immediate neighbor, left first on ties, until at least 70% of allocated volume is included. vp_val and vp_vah are outer edges. value_area_width is VAH − VAL in USDT. inside_value_area includes both edges.
- vp_hvn_above and vp_hvn_below are nearest interior local maxima strictly above and below close. Require mass greater than the left neighbor, at least the right and at least mean bin mass. vp_lvn_above and vp_lvn_below reverse those comparisons. Tied plateaus use the left edge. Missing nodes are null.
- distance_poc, distance_vah and distance_val are 100 × (close − level) / close.
- Price-range overlap assumes uniform intraminute volume density. Exact trade locations cannot be inferred. A future aggTrades adapter can accumulate observed sizes in price bins and reuse levels independently of allocate.

## Taker flow and divergence (10 fields)

Use Binance base asset volume V and taker_buy_volume B in the same units. Reject values outside 0 ≤ B ≤ V. Quote turnover is excluded. Check V2 volume_delta against B − (V − B) within 1e−10 × V + 1e−10 before use. Never infer side from candle color.

- cvd, cumulative_buy_volume and cumulative_sell_volume sum delta, B and V − B from a zero baseline, including the first valid bar. cvd_change_5 and cvd_change_20 subtract CVD five and twenty observations back. cvd_slope_20 is the ordinary least squares coefficient on time indices 0 through 19 ending now, denominator 665.
- delta_ratio is delta / V for V > 0. It equals 2 × buy_pressure − 1 and 1 − 2 × sell_pressure. delta_zscore uses the prior 20 deltas.
- bullish_cvd_divergence requires a lower swing low and higher CVD at that origin than the previous confirmed low. bearish_cvd_divergence requires a higher high and lower CVD. Read the origin three bars behind the StructureStream flag, validate its price and emit only on confirmation. Clear pivot references when structure is unavailable. No prior comparable pivot gives NA. An evaluated non-event is zero.

## Volume dynamics (10 fields)

Use strictly prior reference samples for distributions. Missing history, zero variance for z-scores or zero denominator yields NA. Defaults are research choices. Changing configuration retains the column names, so keep the configuration with any export.

- relative_volume_50 divides V by the prior long mean. Existing volume_ratio uses 20 prior bars. volume_zscore_20 and volume_zscore_50 use prior short and long population standard deviations. volume_spike requires short z ≥ 2. volume_exhaustion requires a spike with absolute candle body ≤ 20% of range, including a flat body.
- volume_momentum is first difference. volume_acceleration is second difference. volume_percentile is 100 × (lower count + half tied count) / 100 over the preceding 100 observations.
- trade_count_ratio divides current trades by the prior short mean count. average_trade_size is base volume per trade.

## Price and volume interaction (8 fields)

- bullish_volume_divergence and bearish_volume_divergence use the same confirmed lower low or higher high tests and require less volume at the new extreme for both directions.
- Response R = (close − open)/(high − low), zero on flats. buying_absorption_proxy requires a volume spike, delta_ratio ≤ −0.4 and R ≥ −0.1. selling_absorption_proxy requires a spike, delta_ratio ≥ 0.4 and R ≤ 0.1. These are OHLCV heuristics. Hidden orders, trader identities and actual order-book absorption are unobserved.
- accumulation_distribution accumulates V × (2 close − high − low)/(high − low) with zero flat contribution. chaikin_oscillator subtracts EMA10 from EMA3 of that line, seeded at the first line value, available after ten bars. price_volume_trend accumulates V times simple close return starting at zero.
- volume_breakout_confirmation requires a spike and positive delta on bullish BOS or negative delta on bearish BOS. Missing structure gives NA.

CVD equals cumulative buys minus cumulative sells within rounding. Absolute cumulative levels depend on start time, segment length and asset units. PVT, A/D, OBV and CVD have distinct signed increments. The redundancy report describes identities and reference checks, not predictive importance. Avoid treating equivalent transforms as independent evidence.

## Outputs

The five volume_*.csv reports cover feed statistics, data quality, allocation errors and POC quantiles, per-feature coverage and mathematical redundancy. Unsuffixed reports cover all feeds. Pilot reports have a symbol suffix. Missing percentages include warmup, unavailable nodes and invalid rows. Per-feed time measures generation and process peak memory is sampled at that point. See [offline examples](../reports/volume_examples.html) for an event-rich 100-bar window per feed selected for illustration after computation. The horizontal profile describes only the final close. Selection uses ten points per divergence and one per spike, earliest maximum wins. Examples do not estimate trading performance.

