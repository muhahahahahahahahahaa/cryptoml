# Independent 15-minute label research v1

This offline experiment reads local Binance Spot V2 and USD-M V2. It never contacts an exchange. Each observation is an independent hypothetical trade. Overlapping entries, opposite directions and simultaneous rules cannot be summed into portfolio performance. No model selection, prediction or account P&L is performed.

## Reproduction

From the repository root in PowerShell, use one writer. A pilot symbol selects every matching venue.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m unittest discover -s tests
.\backend\.venv\Scripts\python.exe -m labeling.resume_labels --pilot BTCUSDT
.\backend\.venv\Scripts\python.exe -m labeling.resume_labels --pilot 1000SHIBUSDT
.\backend\.venv\Scripts\python.exe -m labeling.resume_labels
.\backend\.venv\Scripts\python.exe -m labeling.verify_labels
.\backend\.venv\Scripts\python.exe -m labeling.reports
```

Only use the report command after verification. The writer checks free space and fingerprints. It reads one symbol and processes one direction at a time. Within a direction, 65,536-row decision chunks share the complete projected minute timeline so no artificial block-end censoring occurs. ZSTD Parquet row groups hold at most 32,768 rows. Files stage beside destinations. The shared commit routine checks destinations for concurrent changes, keeps backups and rolls back handled failures. A checkpoint publishes last. On interruption rerun the writer. It reuses a direction only when fingerprints match and all recorded files pass SHA-256. A changed source, configuration or calculation forces replay. Version 1 stores a single active experiment per partition. Use a distinct version before changing a published configuration for parallel comparisons.

## Inputs and separation

Spot uses the V2 research_volume/spot snapshot with 266 fields plus V2 quality and minute features. Futures uses its native 266-field research and 316-field research_enriched lineage, technical eligibility, processed 1m klines, mark prices and funding. Spot V2 valid and complete 15m rows and Futures technical rows form the decision universe. The [quality gate](../analysis/data_quality.md) and [Futures policy](../analysis/futures_features.md) define segment resets and availability assumptions. Missing optional Futures sources disable only rules requiring them. Native contract prices are used throughout each Futures simulation, including 1000SHIBUSDT. Ratios remove the common contract unit. There is no cross-market execution substitution.

The branch under data/research_labels is independent of model inputs. All times are UTC milliseconds. Every product uses v1 / market / symbol / direction partitions except the checkpoint filename, which includes direction.

* spot and futures hold strategy candidates with reasons and source signal timestamps. The feature snapshot at decision_time and the original V2 alignment logs provide underlying source clocks.
* baseline holds label, label end, reason and keys for each horizon. The baseline has no strategy filter. outcomes holds its full execution audit, barriers, timing, costs and excursions. The same baseline candidate_id intentionally repeats across horizons.
* strategies holds 16-bar strategy labels. Join to outcomes on market, symbol, timeframe, decision_time, direction and barrier_config_id using the baseline strategy on the outcome side. outcome_row is a local lookup only. Each strategy keeps a distinct strategy_id and candidate_id. This representation avoids duplicating identical execution paths.
* quality contains unresolved rows with distinct ambiguous, incomplete or invalid reasons. checkpoints records the input, configuration, code and output fingerprints.
* The full label key adds strategy_id to the six execution keys. Candidate identity includes market, instrument, timeframe, side, strategy and decision. Never use row offsets as cross-file IDs. Keep candidate and outcome files outside feature discovery. Only the explicit allowlist in strategies/entry_candidates.py is accepted by matrix. Future outcomes, labels, realized costs and event clocks are forbidden as model inputs. Reserve a final chronological period and purge overlapping label intervals before any subsequent fitting. Full-history descriptive reports are not an out-of-sample evaluation.

## Decision rules

d = +1 for long and −1 for short. Spot allows +1 only. Use closed 15m features at the inclusive close plus 1 ms. This is modeled historical availability, without measured transport latency. The 1h trend is the existing causal as-of feature. Comparisons with missing inputs fail. Each independent RULES entry in strategies/config.py sets k or disables the rule with None. Candidate reasons store the rule, threshold and side.

| ID | Default test |
|---|---|
| trend | d × (EMA20 − EMA50) > 0, 1h trend = d and ADX14 ≥ 20 |
| pullback | Same EMA order, d × (wick − EMA20) ≤ 0 × ATR14 and d × (close − EMA20) > 0. Wick is low for long and high for short. |
| breakout | Resistance breakout for long or support breakdown for short ≥ 1 |
| retest | Support retest for long or resistance retest for short ≥ 1 |
| bounce | Long, near_support ≥ 1 and close > open |
| rejection | Short, near_resistance ≥ 1 and close < open |
| mean | Long below lower Bollinger band with RSI14 ≤ 30, short above upper band with RSI14 ≥ 70 |
| volume_breakout | Directional breakout flag ≥ 1 and volume_ratio ≥ 1.5 |
| cvd | Confirmed corresponding bullish or bearish CVD divergence flag ≥ 1 |
| reversal | Corresponding bullish or bearish change of character flag ≥ 1 |
| oi | Futures four-bar OI increase ≥ 1 percentage point and d × one-bar return > 0 |
| funding | Futures d × settled funding z-score ≤ −2 |

## Execution and barriers

An Experiment names each experimental preset. The first scheduled open is ceil((decision + latency_ms) / 60000) × 60000. Default latency 1 ms gives the next minute after the decision. Setting it to 0 explicitly assumes the simultaneous boundary open is executable. Never skip silently to another open. An unavailable minute, invalid segment crossing, zero-volume execution bar or unfinished horizon before resolution yields incomplete. Minute volume is a retrospective data-quality check. No future bar selects an entry rule. There is no assumption of measured first-trade latency, depth or available size.

The default SL is the signal close minus d × 1.5 × closed ATR14. This precommits the stop before the entry gap. At reference open E, initial price risk R = d × (E − SL). Reject nonpositive levels, a crossed stop or R/E below 0.0001. Targets are E + d × (2, 3, 4) × R. The primary trade exits fully at TP1 (2R), SL or after 4, 8, 16 or 32 × 15 minutes from entry. The 16-bar preset alone is used for strategies. The distances are hypotheses only.

Other stop methods use stop_factor percent of signal close or stop_factor times ATR, or the nearest valid adverse confirmed swing, support/resistance, profile VAL/POC/VAH or pooled hybrid level. Target methods use target_factor plus 0, 1, 2 units of entry percent, ATR or risk, or up to three favorable ordered levels of the chosen family. Structural levels use the signal close as the reference and are revalidated at entry. Missing secondary targets stay NA. An invalid primary barrier prevents execution. Optional positive tick rounds stops outward and targets outward. Default tick 0 leaves continuous levels because no verified point-in-time precision history is available. Do not infer exchange-valid orders.

For each post-entry minute the open takes precedence. An open through a barrier fills at the observed open. Otherwise use a single touched level as a hypothetical threshold fill, subject to cost assumptions. A double touch without opening resolution is ambiguous (NA). The final minute close is a timeout (0) only if neither barrier resolved earlier. TP is +1 and SL is −1. Intraminute timestamps are minute-end upper bounds. Opening gaps use exact open timestamps. Ambiguous exit_time denotes the censoring upper bound. Unknown ends remain null. Holding and hit durations use minutes. TP2/TP3 hit times are unavailable after TP1 unless the exit open already crossed them.

MFE and MAE are the maximum and minimum signed price movements from E, including zero, divided by E in percent or by R. Only completed pre-exit minutes, the exit minute open and resolved fill are used for touches. Timeout includes the entire last minute. These bounds omit potentially earlier but unorderable exit-minute extremes. There are no post-exit excursions.

## Costs and diagnostics

Zero-cost gross return = d × (X − E)/E for reference exit X. With q = X/E, subtract entry fee + q × exit fee, (1+q) × half spread, (1+q) × per-side slippage and signed funding. Experimental defaults are 4 basis points per commission, 2 bp full spread and 1 bp slippage per side. These are estimates, not historical fee records. The displayed simulated entry includes adverse half spread and slippage for reference. Barrier logic and gross use raw opens and thresholds so costs are charged once. Divide gross and net by R/E for R multiples. No leverage, margin or liquidation model is implied.

Spot funding is zero. Futures funding sums actual rates in (entry, exit] multiplied by the prior completed mark minute close and d/E. The mark is an approximation to settlement notional. A missing required mark, detected settlement interval break, absent coverage or settlement strictly inside an uncertain touch minute leaves net unavailable. An event at the exit minute open is included if after entry. Reported funding intervals tolerate 60s timestamp variation. Without an interval, the 12h cap cannot detect every missing settlement. No realized funding enters features.

The seven CSV files use decision year in UTC. Only observed groups appear. Eligible counts actual entries. Resolved counts TP, SL and timeout and is the denominator for primary rates, gross, durations and excursions. Conservative sensitivity assigns all ambiguous rows to SL and optimistic assigns them to TP, both over resolved plus ambiguous. Neither changes primary labels. Net and funding means use net_n. matched_gross_mean uses the same subset. Costs and returns are fractions. The HTML samples the first observed example per reason and strategy at 16 bars, preferring an entered trade. Full last candles are visual context only.
