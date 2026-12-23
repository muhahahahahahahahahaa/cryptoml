# Spot Long CatBoost retraining V2

Run one writer in D:\CryptoML using PowerShell. Four CPU threads by default. The optional number after pilot or full must match across resumes. The background run started by the initial implementation writes v2_pipeline.log and v2_pipeline.err. Do not launch another writer while it runs.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -u -m ml.retraining.audit
& $py -B -u -m ml.retraining.run pilot 4
& $py -B -u -m ml.retraining.run full 4
# Repeat the same full command after interruption
Get-Content .\v2_pipeline.log -Tail 10
Get-Content .\v2_pipeline.err -Tail 10
Get-Content .\data\ml\experiments\retraining_v2\full\status.json
& $py -B -m ml.retraining.run reports
& $py -B -m ml.retraining.run verify
& $py -B -m unittest discover -s tests
& $py -B -m unittest discover -s analysis
Start-Process .\reports\retraining_v2\full\retraining_dashboard.html
```

The status file is a 20-second training heartbeat. Check trained.json, published.json and the final verification log for completion. Rerun reports only after training completes. Verification reads artifacts. Checkpoint hashes cover training data identity, model files, model inputs and execution outputs. A failed hash check requires investigation. Never overwrite earlier V1 artifacts. The estimated footprint before training was 3–8 GiB, 4–7 GiB peak RAM and 9–16 hours on the target CPU. Times can vary with disk contention.

## Frozen comparison

Use only development files from the registry with timestamps below 2025-12-01 UTC. Do not access the final holdout. The first six-month fold starts 2020-12. This leaves two calibrated development folds before the seven common folds starting 2022-06. Earlier rolling data is unavailable for a common full-length 36-month training period on the prior schedule. Individual symbols enter when available. BTC pilot uses the first two periods only. Preserve TP_FIRST, SL_FIRST and TIMEOUT in that order, 1.5 ATR, 2R and 16 bars.

M0 restores frozen CatBoost models, checks resolved probabilities and reconstructs every decision row. M1, M2 and M3 train on 12, 24 and 36 calendar months. M4 applies 365.25-day half-life weights to expanding data. Native missing handling and no scaling match CatBoost V1. Fit feature selection on at most 384 training rows per symbol. Recompute uniqueness per symbol after purging. Uniform training matches M0 except for M4. Regression uses the predeclared 24-month window only to limit CPU use. R24 estimates net R and N24 estimates net return. No subsequent estimated cost deduction is applied. Constant training means and cost-only predictions are diagnostics. Deciles tied at a single constant have no meaningful ranking.

OOF calibration uses at most 4096 evenly spaced eligible observations per earlier fold, pooled within each method. Prior choice minimizes cumulative previous fold log loss across raw, temperature, logistic and isotonic, with ties resolved by that order. M0 includes the original earlier OOF warmup. Raw and prior scores are predictive controls. Classification portfolios use logistic forecasts. A uses the prior calibration archive's 99th percentile. B and fixed05 use strict 0.10 and 0.05 R. Daily adaptive percentiles use prior UTC days only with 500 observations minimum. Positive30 and Floor90 require strictly positive and above 0.05 R, respectively. N24 ranks return and skips R thresholds. Historical thresholds can use pre-comparison predictions. All common portfolios start flat at 1000 USDT. Simulation uses the existing 1m replay and V1 risk controls. Label resolution affects evaluation only. The decision clock is the frozen development matrix, including unresolved rows, with no synthetic rows outside its bounds.

There are 70 fold/model combinations including ten restored references, 51 base portfolios and 176 additional stress simulations if every fold is available. Cost stress changes execution costs with signals held fixed. Delay stress uses 2 and 5 minutes. Daily changes are marked to market. Monthly trade counts and regime PnL are attributed by entry. Unknown reflects absent 24-hour history, price or liquidity. The volatility proxy is planned stop distance at 1%. Trend uses ±2% trailing daily return.

Primary evidence is lower paired daily mean logistic log loss against M0 with synchronized circular blocks, 10000 draws and Bonferroni over four alternatives and two block sizes. Paired trading comparisons use a separate exploratory family. Fold means weight each period equally. No optimization, threshold tuning or winner promotion. Estimated uncertainty does not account for earlier research on these dates. No claim about live profitability.
