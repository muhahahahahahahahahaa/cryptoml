# Exit Research V1

Development only. Work from D:\CryptoML. Use one writer. V2 scores, ledgers and the verified Spot minute tapes are read only. The program never loads a trained model. All dates UTC. No signal or price at or beyond 2025-12-01 is used. Only E1 M0 A, E2 M3 fixed05, E3 M3 top05 and E4 M0 fixed05 are in scope. Each baseline must match the earlier trade ledger and every day of account equity within 0.000001 USDT before any variation runs.

## PowerShell

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -m unittest discover -s tests
& $py -B -m unittest discover -s analysis
& $py -B -u -m research.exits.audit
& $py -B -u -m research.exits.replay pilot
& $py -B -u -m research.exits.reports pilot
& $py -B -u -m research.exits.verify pilot --publish
& $py -B -u -m research.exits.replay full
& $py -B -u -m research.exits.reports full
& $py -B -u -m research.exits.dashboard full
& $py -B -u -m research.exits.verify full --publish
& $py -B -u -m research.exits.verify full
Start-Process .\reports\exit_research_v1\full\exit_dashboard.html
```

Resume with the same replay command. Keep the successful audit and frozen streams. Mismatched signatures stop processing. Only use --publish to record a newly reviewed report set, including the analyst's FINDINGS.md. Plain verify checks upstream data, run identity, all trade checkpoints, account cash flows and the publication manifest. The initial run uses exit_run.log and exit_run.err.

## Protocol

* Predictions are the V2 logistic forecasts for the original 1.5 ATR, 2R and four-hour target. No win probability is assigned to any modified outcome. Required forecasts are projected without label or resolution columns. Historical percentiles include available pre-comparison forecasts. A uses the archived calibration 99th percentile, fixed05 requires net EV strictly above 0.05R and top05 uses the prior 30 UTC days' 99.5th percentile. The clock starts on 2022-06-01. A BTC pilot retains the original pooled thresholds.
* The 30 primary policies per stream are the shared control, three alternative stops, five targets, six durations, three cost caps, four structure rules and eight management rules. No Cartesian search. Stress was predeclared for base, sl2, tp3, hold120, support, be_fee, trail, half and cost0.15. Each gets 1.5x and 2x friction or 2 and 5 minute latency separately. No trained or adaptive policy selector is used. All comparisons including retrospective rankings are exploratory.
* Stops are anchored to the preceding minute close. ATR is reconstructed as decision risk times anchor divided by 1.5. Targets use actual rounded entry minus stop. Existing research tick and lot approximations, liquidity, correlation and portfolio rules apply. Fees 4 bp, spread 1 bp and slippage 1 bp per side are charged to each executed notional. The pre-entry cost proxy is 0.0012 times stress scale divided by original relative stop distance. Realized R divides net USDT by initial risk including the execution buffer. Cost caps are evaluated at the sizing stage after earlier portfolio guards. Rejection codes record the first failing guard.
* Confirmed pivots are strict extrema in five closed 15m bars in the trailing 24 hours. Latest low and nearest support below reference use a 0.2 signal ATR buffer. Stop bounds are 0.5 to 5 signal ATR. Resistance uses the nearest pivot high above reference less the buffer, within 10 ATR of entry. Missing or invalid levels reject. Invalidation uses a closed 15m break below initial support. Reversal follows the highest subsequent confirmed swing low. Both require a buffer and exit at next open. Constants in replay.py are frozen per experiment.
* Original stop is always active. Time-only removes the profit target. Break-even and 1.5 signal ATR trailing are armed by a completed minute reaching +1R and apply next minute. Cost break-even solves both sides of the cost equation. A stop gap fills at open, a favorable gap at target. If both levels are touched after the open, stop wins. A partial target at the open precedes a later stop. Ladder quantities are rounded down to lots and the final exit takes the residual. Every fill releases proportional cash and planned risk. Partial protection uses the next minute's entry-price stop. Bad candles incur the existing 1% penalty from the prior mark. A horizon crossing the data lock is refused before entry and counted as late.
* Independent matched simulation restarts at 1000 USDT for each frozen candidate. Paired counts intersect each policy with its own base. Common counts intersect all 30 eligibility sets and can be small or empty. These are conditional comparisons. The executable portfolio carries cash, risk and open positions forward. Daily loss halts new entries only. Monthly and recent returns use daily marks. Trade grouping uses entry time. Daily drawdown uses end-of-day observations and recovery includes unfinished underwater spells.
* Trend uses the prior 24-hour return with ±2% cutoffs. High volatility means the original planned stop fraction is at least 1%. Unknown is retained where unavailable. MFE/MAE use the full observed entry through exit bars in price-risk units, so intraminute order is uncertain. Reach and recovery use an independent 240-minute window from entry. Recovery means retouching entry strictly after stop within the window. The +1R conditional statistic uses that same diagnostic window, even if the trade already closed. Missing window data is omitted from that diagnostic only. Never feed these outcomes to entry or sizing.
* Paired daily return differences use the same 10000 circular resamples per block size and seed 9300. One-sided centered p-values have a Bonferroni multiplier of 232. Confidence intervals are unadjusted. The dashboard embeds representative minute sequences per symbol and policy, favoring multiple fills or activation. Date controls apply to the equity, drawdown and monthly panels. Recommendation examples are historical execution-time records. NO_TRADE rows deliberately leave unavailable sizing fields blank. Quantity percentages describe intended splits. Actual fills are in the ledger.

