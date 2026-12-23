# Probability calibration and expected value

Run from D:\CryptoML with the existing backend virtual environment. No network, model training, API changes or order placement. Use a single writer for each scope. All commands operate only on the verified development files. The historical baseline remains immutable.

```powershell
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -m ml.calibration run --scope pilot
& $py -B -m ml.calibration verify --scope pilot
& $py -B -m ml.calibration reports --scope pilot
& $py -B -m ml.calibration run --scope full --workers 2
& $py -B -m ml.calibration resume --scope full --workers 2
& $py -B -m ml.calibration verify --scope full
& $py -B -m ml.calibration.validate_artifacts --scope full --batch 32768
& $py -B -m ml.calibration reports --scope full --workers 1 --thresholds 0.05 0.1 0.2
& $py -B -m ml.calibration.dashboard --scope full
& $py -B -m unittest discover -s analysis
& $py -B -m unittest discover -s tests
node tests/calibration_offline.cjs reports/calibration/full/calibration_dashboard.html
Start-Process .\reports\calibration\full\calibration_dashboard.html
```

Use resume for an interrupted run. Run regenerates the specified calibration artifacts. Verify checks the frozen source and recursive signatures. validate_artifacts independently compares the raw input and recomputes EV, costs and the positive-EV action in batches. Reports are reproducible from completed checkpoints. Rerun reports after an interruption. Output publication uses atomic file replacement, with the JSON commit marker written last for predictions. An interrupted replacement that leaves a hash mismatch fails closed. Investigate it before regenerating. Keep 15 GiB or more free. Workers bound CPU library threads, one variant/model/fold at a time.

## Research design

The pilot filters BTCUSDT from the completed full baseline. Primary includes five variants, 44 validation folds before warmups. Matched contains four Futures variants on comparable keys, 32 folds before warmups. Each uses CatBoost, XGBoost, LightGBM and logistic regression. The dummy and single-fold weighted sensitivity runs are outside the four-model calibration comparison. The two experiments stay separate. Matched pairs require identical ordered symbol, decision, label end and outcome. The class order is TP_FIRST, SL_FIRST, TIMEOUT. Decision time is the first millisecond after the closed 15m candle. The original 1m simulation has a 1.5 ATR stop, a 2R target and 16 bars (4h). All outcome ends precede 2025-12-01 UTC. No locked or subsequent feature or outcome rows are used.

For each model and variant the first fold is warmup. Sample up to 4,096 evenly spaced valid rows per preceding OOF fold. Purge any end at or after the new fold start. Fit pooled temperature (scalar on log probabilities), multinomial logistic (log probabilities), and one-vs-rest isotonic with row normalization. Zero isotonic mass falls back to raw. Raw is a full candidate. prior_choice uses the lowest cumulative previous evaluation-fold log loss, with raw first on ties. No model selection uses the current fold. All model, strategy, threshold and best-row comparisons remain exploratory. The leaderboard averages folds equally. Net summaries weight by observed signal count. Missing funding leaves realized net missing. Coverage uses all valid candidates. Low sample means fewer than 100 realized per cell or 500 in aggregate. Instability means fewer than four active folds or below 60% positive active folds.

## EV and decisions

The registry ATR is already divided by the decision close. Planned risk is 1.5 times this value. For each class estimate the earlier mean deviation of signed gross return in planned R from the corresponding barrier (2, -1, 0) and apply it to current planned risk. This captures average execution deviations and actual historical timeout behavior. The implied exit/entry ratio is 1 + side times expected signed gross, with side +1 for long and -1 for short. Commission, half-spread and slippage apply to entry and exit once each. Historical signed funding equals gross minus net minus those three frictions. The forecast uses the earlier pooled signed mean for the same direction. Spot funding is zero. No current fill or realized path enters a forecast. Conditional means and funding are coarse pooled estimates. They ignore intraday funding regimes, liquidity variation and symbol-specific execution. Net R divides by planned risk. Realized R uses the label's fill-relative risk.

Each ZSTD Parquet under data/ml/experiments/calibration_v1/{pilot,full}/experiment/variant/model contains one fold, one copy of raw probabilities, common payoffs and metadata, and method-prefixed probability, forecast and decision fields. Returns are fractional (multiply by 100 for percent). signal_time and decision_time are UTC milliseconds. The y, label_end_time, gross_return, net_return, net_r_multiple, holding_minutes, mfe_percent and mae_percent fields are evaluation-only. The positive-EV decision is persisted. Additional masks and R thresholds are calculated at report time. The strategies bitmask follows strategies.config.RULES insertion order and links frozen development candidate references. Spot excludes oi and funding. The same historical sample supplies the EV-R quantiles, TP top-decile cutoff and decile boundaries, recomputed with that fold's calibrator. Ties can change coverage. No-trade and empty cells have undefined realized metrics.

## Reports

Open reports/calibration/full/calibration_dashboard.html in a recent offline Edge or Chrome with DecompressionStream support. Selector changes operate on embedded data. Candidate-level diagnostic charts are independent of policy. Strategy views compare all and positive EV within each compatible rule. Aggregate symbol ALL is distinct from individual symbols. Never add the two together.

Calibration ECE/MCE use ten equal-width top-confidence bins. Class diagnostics use separate binary bins. Brier sums the three squared errors. Rank IC is Spearman correlation between expected net R and realized fractional net. The cost stress multiplies trading frictions only, holding signed funding and selected candidates fixed. Confidence bands lo1/hi1, lo7/hi7 and lo28/hi28 use 400 synchronized resamples of disjoint calendar blocks for pooled signals within each fold, requiring four occupied blocks. Sparse results can be unreliable. Intervals are pointwise, without a multiple-testing correction. Trades overlap in time and across assets. These estimates do not describe executable portfolio P&L, drawdown, leverage or annualized returns.

