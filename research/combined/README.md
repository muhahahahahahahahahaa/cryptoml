# Combined exits V2

Research only, Spot Long, 2022-06-01 through 2025-11-30 UTC. All V1 inputs stay read-only. The only probability scores here belong to the original frozen entry model and original barriers. The development evaluation has been examined in earlier studies. No result here constitutes an independent confirmation.

## PowerShell

Run sequentially with one writer. The original simulation log is comb_run.log and errors are in comb_run.err. Reuse the full command after interruption. Each completed run has a hash-checked checkpoint. Resolve a source or manifest mismatch before resuming. A version change needs a new output root.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -m unittest discover -s tests
& $py -B -m unittest discover -s analysis
& $py -B -u -m research.combined.run pilot
& $py -B -u -m research.combined.run full
Get-Content .\comb_run.log -Tail 10
& $py -B -u -m research.combined.reports
& $py -B -u -m research.combined.dashboard
& $py -B -u -m research.combined.verify
Start-Process .\reports\exit_research_v2\full\combined_dashboard.html
```

The first run of each scope saves experiment_manifest.json before any portfolio. The checked-in report set includes a Mongolian analyst review. The --publish flag on verify creates a manifest only after a reviewed report set has been generated. Normal verification recomputes source signatures, validates all runs and checks existing report hashes.

## Protocol and units

P00 through P15 encode stop, target, hold and filter with weights 8, 4, 2 and 1. Unset means 1.5 ATR, 2R, 240 min, no extra filter. Set means 2 ATR, 3R, 360 min, cap 0.15R. P15 vs P00 is the primary hypothesis for each entry. All other contrasts are exploratory. The first 20 runs reproduce V1 base, sl2, tp3, hold360 and cost0.15, with exact minute and rejection-code identity, price tolerance 1e-8 and equity tolerance 1e-6 USDT.

Signal estimates use the original 15m decision anchor and unrounded stop fraction. The estimate in R is 0.0012 divided by the new relative stop. Widening from 1.5 to 2 ATR therefore multiplies estimated cost R by 0.75. The 12 basis point estimate is frozen across execution stresses. The signal mask is independent of exit outcomes. Sizing occurs at the executable rounded open after one, two or five minutes with actual gap, rounded stop and stressed planned friction plus 10 bp buffer. No high, low or close of that minute enters sizing. Targets are multiples of the actual risk distance, so nominal ATR targets can differ from realized price distances. Open positions keep the horizon, target and stop from their own signal. V1 sizing, risk, liquidity, correlated exposure, tick/lot, gap and conservative ambiguity semantics remain in force. Cash is unlevered. Missing in-trade quotes use the V1 adverse 1% mark and unresolved code. Ledger units are USDT. Fill timestamps are minute offsets from 2020-06-01 UTC.

Each primary strategy also has independent matched outcomes with fresh 1000 USDT per candidate. The last matched decision is at least 365 minutes before lock for every policy. Paired means use the overlap with P00. Common means require all 16 executions. Factorial candidate effects sum realized R on each signal day, with zero for a skipped opportunity. This models changes in availability without representing account returns. Continuous simulations retain the V1 late-entry guard for the actual latency and horizon. No minute beyond the lock can complete a position.

Returns are compounded from UTC day-end equity. Annual exponent is 365/days, monthly is 1/42. Risk time counts minute closes above 2% open risk. Loss minutes count those at or below the daily loss threshold, halt minutes include the rest of the day. Drawdown includes active spells, completed recovery measures trough-to-peak restoration in days. Outcomes and costs are grouped by entry time. MFE/MAE use observed bars including the exit minute. Intraminute sequence is unknown. Reach probabilities use the fixed 240-minute diagnostic window from entry and can include observations after exit. These data never influence execution. Timeout attribution divides timeout net by total net, which can exceed one or be negative.

Trend uses the preceding 24-hour return at ±2%. Volatility uses the original planned 1.5 ATR distance threshold of 1%, independent of policy. Liquidity uses previous minute quote volume against the lagged median of 96 quarter-hour closing-minute samples. Missing history stays unknown. Regime and symbol tables attribute ledger PnL. They do not rerun the account.

## Selection and uncertainty

Seven consecutive half-year folds. At each boundary only earlier folds, excluding their last day and all trades ending beyond that cutoff, can affect the choice. Each eligible policy needs at least 40 closed trades at both 1x and 2x cost and positive pooled sums of net realized R for each. Score is the median fold mean R minus half its population standard deviation minus worst fold daily drawdown plus half the median stressed fold mean R. Empty folds contribute zero mean. At least two earlier folds are required. Choose the largest positive score, then lowest ID, otherwise cash. Replay the selected orders continuously by decision time. Switching to cash blocks new entries and retains earlier exits. Fixed P00, P15 and cash comparisons use the same calendar. This is an internal chronological check.

Each paired mean daily difference uses synchronized circular blocks of length 7 and 28, seed 9300 and 10000 samples. Report two-sided 95% percentile intervals and one-sided centered improvement p-values. Bonferroni adjustment is per block across 4 primary or 56 exploratory tests. Evidence must survive both lengths. Factorial contrasts average the eight positive-sign cells minus the eight negative-sign cells for products of coded factor signs. The 4 main and 11 interaction contrasts have unadjusted descriptive block intervals. The entries overlap and share a market history.

For each P00/P15 stream run eight additional retrospective portfolios. Exclude the best symbol, meme coins, best month, best fold or top 5% of winning trades by removing their signals. Separately restrict to BTC/ETH, high volatility or low volatility. Rank by ledger net attributed to signal period. These exclusions use hindsight and are diagnostics only. No such information enters selection. The 64 exclusions and four continuous selectors are outside the 576-grid count. Dashboard replay embeds the first resolved trade per available symbol and policy. The date controls affect the equity, drawdown and monthly panels.

