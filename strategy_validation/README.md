# Strategy validation V1

All times UTC. Only frozen development inputs ending before 2025-12-01 are eligible. The final holdout stays locked. Run in PowerShell from D:\CryptoML. Allow the pilot to finish before full validation. Repeat either run command to resume. Avoid running two writers for the same scope. Use the original environment and leave SV_OUTPUT unset.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -m strategy_validation.run --scope pilot
& $py -B -m strategy_validation.run --scope full
& $py -B -m strategy_validation.sim --scope full --verify
& $py -B -m strategy_validation.dashboard --scope full
& $py -B -m strategy_validation.verify --scope full
& $py -B -m unittest discover -s tests
& $py -B -m unittest discover -s analysis
Start-Process .\reports\strategy_validation\full\strategy_validation_dashboard.html
```

The pipeline verifies upstream fingerprints, rebuilds predictions with prior calibration, replays portfolios, checks their ledgers, produces diagnostics and publishes a report manifest. A resume checks prior hashes and rebuilds derived tables. Investigate any mismatch before continuing. Keep protocol.json and the original source artifacts unchanged. Experiment files live under data/ml/experiments/strategy_validation_v1. The two report folders under reports/strategy_validation separate pilot and full results.

## Interpretation

* BTC pilot uses the same historical cross-asset calibrator. A and B use the same Spot CatBoost model at different thresholds. C uses Spot XGBoost and D uses Futures technical LightGBM. A missing target near the cutoff can truncate the nominal decision clock. A blank diagnostic represents unavailable evidence.
* Compare gross R, cost as a fraction of planned risk and net R separately. Eligible scores, candidates and fills have different denominators. Approval and execution coincide for immediate fills. Candidate outcomes use the source labels. Executed R uses actual portfolio cash flows. A daily stop blocks additional entries. Existing positions can lose more.
* Daily thresholds use only earlier UTC dates with at least 500 observations. The nested selectors need two earlier periods and 40 trades, omit the last day of each prior fold, stress historical friction and can abstain. See protocol.json for the exact objective. Retrospective winner exclusions are sensitivity diagnostics. Removing the largest winners from the ledger ignores position replacement.
* Regimes use trailing 24-hour return with ±2% boundaries, planned risk at 1% and closing-minute quote volume relative to 96 prior quarter-hour samples. Regime drawdown follows attribution by entry order. Sampled drift statistics use up to 384 observations per symbol and window, with a prior 180-day reference. Drift alone does not establish loss of predictive power.
* Daily circular block resampling uses synchronized draws, 7 and 28 day blocks and 10,000 repetitions. Multiplicity includes both block lengths. PSR and DSR use approximate moment assumptions. Related policies, different start dates and repeated development exploration limit inference. A single PBO estimate would require comparable exchangeable partitions across the nested policies. No result establishes future profitability or authorizes execution.
