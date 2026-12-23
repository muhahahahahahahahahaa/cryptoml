# Backtest V1 · local development research

Run in PowerShell from D:\CryptoML using one writer per stage. Existing outputs can be verified without regeneration. The independent checks never require final holdout access.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'

# Frozen configuration, audit and decision-time replay
& $py -B -m backtesting.ev_audit
& $py -B -m backtesting.markets
& $py -B -m backtesting.execution_audit
& $py -B -m backtesting.signals

# Tests
& $py -B -m unittest discover -s tests
& $py -B -m unittest discover -s analysis

# BTCUSDT pilot
& $py -B -m backtesting.engine run --scope pilot
& $py -B -m backtesting.engine verify --scope pilot

# All markets
& $py -B -m backtesting.engine run --scope full

# Resume an interrupted simulation instead of starting again
& $py -B -m backtesting.engine resume --scope full

# Verify before publishing
& $py -B -m backtesting.engine verify --scope full
& $py -B -m backtesting.reports
& $py -B -m backtesting.robustness
& $py -B -m backtesting.random_control
& $py -B -m backtesting.verify
Start-Process .\reports\backtesting\full\backtesting_dashboard.html
```

A partial pilot resumes with --scope pilot. The pipeline module verifies a completed pilot, resumes the full run, verifies and publishes. Rerun an interrupted audit or publication stage. The market cache and decision scores use per-instrument and per-fold checkpoints. Scenario Parquet files use atomic replacement and a last-written checksum manifest. Verification rejects mismatches. Regenerate only the affected new research stage after investigating source drift. Source files and calibration_v1 are read-only inputs.

## Boundary and clocks

The root is data/ml/experiments/backtest_v1. frozen.json precedes the simulation. Source references are local development artifacts with an exclusive 2025-12-01 UTC boundary. Spot Parquet reads use a projected timestamp predicate. The cache fingerprints mixed files using file size and timestamp and checksums the development extracts. Futures inputs use monthly files before December 2025. The simulator reads no labels. Signal timestamps come from the development decision clock including unresolved rows. The original target calendar itself is conservatively right-censored by 241 minutes. No entries that could extend beyond the simulation boundary. The first fold of each market is calibration warmup.

Primary model bundles are replayed on frozen development features under their original outer folds. Overlapping probabilities must reproduce the baseline. Each historical calibrator uses at most 4096 valid earlier OOF rows per preceding fold. The original percentile and winner are retained. All candidates are reconsidered regardless of whether the historical outcome was incomplete. A and B use Spot CatBoost with logistic calibration and respectively historical top 1% and above 0.1R. C uses Spot XGBoost above 0.2R. D uses Futures Technical Long LightGBM above 0.05R. E uses positive Spot CatBoost with closed RSI <= 30 and close below the lower Bollinger band. F/G/H are positive-EV CatBoost Enriched Long, Technical Short and Enriched Short. Controls include A and D raw and prior-choice. Futures uses D+H, combined uses A+D+H. Standalone Spot and combined begin June 2020, standalone Futures June 2022. All end at the end of November 2025. Do not compare annual opportunity counts without considering different start dates.

## Execution

The first eligible 1m open after a strictly positive sub-minute latency is one minute after the 15m decision timestamp. Stress runs enter after two or five minutes. Signals are sorted by timestamp, descending expected R and instrument ID. Inventory, margin, participation and correlation checks precede entry. Only earlier closed candles supply size and correlation information. The entry open determines the final quantity and fill. Stop is anchored to the preceding 1m decision close at 1.5 ATR in normalized units. Target is 2 times entry-to-stop distance. Stops fill at the worse opening price on a gap. Favorable gaps are capped at target. Stop first is the default for ambiguous bars. A 240-minute timeout fills at the final close. No new position can use an intraminute exit at that same open. Reported exit timestamps identify the minute, without an inferred tick order. Partial fills resize entries to available capacity. Exits close the remaining quantity in one fill. No depth reconstruction.

Entry and exit each deduct 4 bp commission, 1 bp half-spread and 1 bp slippage exactly once. These are separate expenses on the ledger. Sizing adds a 10 bp adverse reserve. Per-trade risk 0.5%, total open risk 2%, equity-based notional limits of 45% per instrument and 100% gross. A 65% cluster cap uses absolute trailing 96 closed 15m return correlations >= 0.7, treating unavailable history as correlated. Cooldown 15 minutes. One active position per underlying across both venues. A 10% drawdown halves sizing capital. After 2% daily loss, suspend new entries to next UTC day. Existing positions continue. Limits apply at admission, not continuous rebalancing. Mark-to-market movements and fees may cause post-entry excursions. The breach count measures minutes exceeding the gross notional, cash or aggregate risk bound. Entry liquidity capped at 1% of the last closed minute's quote turnover. Late/missing prices or funding are handled explicitly. Missing execution bars while open trigger an unresolved proxy exit at the last mark with a 1% adverse penalty, stressed at 3%. Buy-and-hold carries last observation across gaps and flags those periods. It is an unconstrained BTC cash benchmark.

All prices and quantities are in native quote and contract units. 1000SHIBUSDT represents 1000 SHIB per quoted unit. Do not multiply its native notional again. Historical point-in-time order filters and bracket schedules are unavailable. Tick, step and minimum assumptions in engine.filters are fixed approximations, not a historical exchange replay. Futures reserve isolated notional / leverage. Signed settlements use the mark immediately before the funding event, debited to the position, applied before intrabar exits to positions opened before the funding minute. Missing funding >12h is flagged. Intraminute ordering is approximate. Liquidation checks adverse mark extremes before other exits using 2.5% maintenance, stressed at 1% and 5%. Loss beyond isolated collateral is capped and recorded separately. No exact bankruptcy prices, liquidation fees or order book.

## Metrics

All accounting in USDT. Daily UTC equity equals free cash plus reserved principal plus unrealized PnL including unsettled position funding. Peak drawdown uses minute-end marks. Daily drawdown, longest underwater period and recovery from deepest daily trough use end-of-day equity. Daily Sharpe and downside Sortino use 365 days, zero risk-free rate and downside target zero. Annualized growth uses calendar days and requires a year. Block bootstrap uses 10,000 circular paths per base scenario per 1/7/28-day block with synchronized portfolio returns and seed 9300. Ruin means touching half of initial equity. Daily sampled paths omit intraday extremes and cannot establish future probabilities.

concentration_analysis.csv removes trades from realized PnL retrospectively. exclusion_replays.csv reruns the chronological order stream after exclusions. random_cluster_control.csv applies 32 seeded weekly shifts of A's signal clusters by 15 minutes to one day, using the decision risk at the new clock. This supplements the independent random signal-frequency benchmark. Neither is a prospective control. Regime codes -1,0,1 refer to trailing daily price moves below -2%, within the band or above 2%. High volatility means planned risk >=1%. The dashboard limits replays to 24 per scenario, grouping long paths to roughly 100 bars. Complete ledgers are in Parquet. Times signal, entry, exit are minute offsets from June 1, 2020 UTC. Millisecond timestamps are available separately. The independent accounting tolerance is 0.000001 USDT.

