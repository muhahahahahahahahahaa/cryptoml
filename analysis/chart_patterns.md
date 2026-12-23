# Confirmed chart patterns

From the project root in PowerShell run tests, stage a BTCUSDT pilot, build or resume Spot history, or verify published hashes and report counts.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.resume_chart --pilot
.\backend\.venv\Scripts\python.exe -m collectors.resume_chart
.\backend\.venv\Scripts\python.exe -m collectors.verify_chart
```

The pilot writes data/chart_patterns/spot/.stage/pilot.html. The full run writes [offline examples](../reports/chart_pattern_examples.html) and reports named chart_pattern_statistics.csv, chart_pattern_events.parquet, chart_pattern_quality.csv and chart_data_quality.csv. Examples show the highest scoring observed confirmation per symbol, interval and pattern. They illustrate geometry and have selection bias.

The chart_patterns/spot tree under data contains 15m, 30m, 1h and 4h Parquet files with two time keys and 30 fields per bar. Only the 15m layer joins the unchanged 196 MTF fields in data/research/spot/{symbol}/15m.csv and .parquet. Higher layers remain independent. Match later by closed availability and instrument. ChartStream supports a separate usdm identity. Real contract mapping, metadata validation and a Futures publisher are pending.

## Time and lifecycle

Call ChartStream.update with successive ordered closed batches for one venue (Binance), market, symbol and interval. Process rows in order. On gaps, invalid times, unfinished bars, invalid OHLCV, zero volume or flat range, clear state and invalidate pending candidates. A valid bar after a gap starts a new run. The conservative flat exclusion respects existing structure resets even when trades are legitimate. No candles are inserted.

Time is UTC milliseconds. A StructureConfig swing flag at close i identifies the high or low at i−3. Verify its stored price against that bar. Ignore simultaneous high and low flags as ambiguous. Keep the more extreme consecutive same-side pivot for future candidates. Retain at most 64 alternating pivots. Only new pivots form candidates. Existing candidates keep frozen geometry. The pattern ID hashes venue, market, symbol, interval, name and ordered occurrence times. Event rows give pivot open times and inclusive confirmation closes separately. start_time and end_time delimit the pivot set.

Local true range is max(high−low, |high−previous close|, |low−previous close|), initially high−low. ATR A uses a running mean through 14 then Wilder updates with factor 1/14. Freeze it on formation. Discard formations outside the projected channel at the formation close. First consider breakouts against prior state, then ingest the current pivot. A closed price strictly above U + 0.15A or below L − 0.15A confirms the corresponding allowed direction if quality passes. Opposite or low-quality breaks invalidate. Wicks alone do nothing. Expire when boundaries meet or age from first pivot reaches 200 bar steps. A new pivot cannot retroactively confirm an earlier close.

## Geometry

All defaults are experimental. Use ChartConfig in collectors/chart_features.py. For each alternating suffix require correct local high/low order, first-to-last span 10 to 199 steps and total excursion ≥ H = 1.5A. T = 0.5A. Line coefficients are slope and intercept in price per UTC bar index (open milliseconds divided by step). Unless specified use a horizontal outer boundary at the extreme opposite the breakout. For mirrored rules multiply prices by −1 and reverse directions. Prior rise means first high exceeds the close ten bars earlier (earliest available if shorter) by at least H. Reversals require this rise and a middle pivot in the middle half of elapsed time.

- Double top / bottom. Three pivots H-L-H with endpoint difference ≤ T, both peaks at least H above the trough. Break down through the trough. Mirror for bottom.
- Triple top / bottom. Five pivots H-L-H-L-H. Peak spread ≤ T, trough spread ≤ 2T and lowest peak ≥ highest trough + H. Break below the line through the troughs. Mirror for bottom.
- Head and shoulders / inverse. Same five-pivot depth, neckline and trough rules. Shoulder difference ≤ T and head above both shoulders by more than T. Mirror for inverse.
- Rounding top / bottom. Seven pivots. Let e be mean rim height, h the smaller interior high minus e, x normalized elapsed time. Require h ≥ H and all four highs within T of e + 4h x(1−x). Central trough above both outer troughs, outer trough difference ≤ T. Break through the outer trough line. Mirror for bottom.
- Cup and handle / inverse. Prior rise and six pivots H-L-H-L-H-L. Rims and bowl lows each agree within T. Depth D from lower rim to lowest bowl low ≥ H. Interior high below lower rim by more than 0.35D. Handle declines 10–50% of D within half the cup duration. Break above higher rim. Mirror for inverse.
- Six-touch channels. Fit upper U and lower L through first and third highs and lows respectively. Middle contacts deviate by at most T. Initial width W ≥ H and final width positive. Let a,b be total changes in U,L over the channel. Convergence requires final width ≤ 0.8W. Parallel means |a−b| ≤ T.
- Ascending triangle requires convergence, |a| ≤ T and b > T, break up. Descending requires convergence, |b| ≤ T and a < −T, break down. Symmetrical requires convergence, a < −T and b > T, either break.
- Rising wedge requires convergence and b > a > T, break down. Falling wedge requires convergence and a < b < −T, break up. Rectangle requires parallel and |a|, |b| ≤ T, either break.
- Bull flag / bear flag. Seven pivots with a pole leading into the six-touch channel. Bull pole rises by at least max(3A,2W) in no more than the channel duration. All consolidation pivots stay at or below pole top and retrace at most 60%. Parallel channel with a,b < −T. Break up. Mirror for bear.
- Bull pennant / bear pennant. Same pole and retracement rules with converging a < −T and b > T. Break in pole direction.

## Scoring and fields

Quality is the normalized weighted sum of five components. Defaults are 40% fit, 20% spacing, 20% breakout, 10% contraction and 10% expansion. Fit = 1 − 0.5 × error/T. Error is endpoint spread, triple peak spread, shoulder spread, maximum quadratic residual, maximum cup rim or bowl spread, or maximum middle contact residual respectively. Spacing = shortest over longest adjacent pivot interval. Breakout = min(1, absolute distance beyond the unbuffered boundary / A). Contraction indicates smaller last than first pivot volume. Expansion requires volume ≥ 1.20 times the preceding 20-bar mean. Minimum score 0.60. Scores measure rule fit only.

The first 20 nullable Int8 flags mark new confirmations. Invalid rows and warmup before max(21, minimum span + 4) consecutive usable bars are NA. After warmup a zero indicates no confirmed candidate, including when no qualifying suffix exists. Keep one confirmation per name per candle by quality then ID. Suppressed alternatives remain in the event log. Different names can coincide. Count all winning names by direction. Summary quality, direction, inclusive duration, buffered level, height and volume flag use highest quality then declared pattern order, otherwise NA. Height uses full excursion, initial channel width or pole height. Bars since confirmation starts at zero and resets to NA at breaks. Event-only later outcomes never enter features. Detection frequency divides unique confirmations by evaluated bars. Per-feed generation time and process peak MiB repeat for each name.

## Verification and limitations

Generation stages a dataset, replays it in different batch sizes, checks breakout timing and prices, lifecycle events, every original field and CSV parity. Resume validates completed datasets by source, schema, configuration, engine and output digests. Interrupted individual feeds restart from their beginning. Run only one writer. Publication replaces individual files with rollback for caught errors. Rebuild after input changes. Verification checks published digests against the manifest.

The diagnostic compares the original indicator formulas on uninterrupted observed rows versus separate runs split at timestamp gaps and invalid timestamps. Exclude invalid timestamps from comparison. Count differences including warmup nulls with relative tolerance 1e−10 and absolute tolerance 1e−14. affected_columns stores per-column counts. Counts overlap. Among 3,542,457 rows on the four chart intervals, 3,474,816 changed in at least one field, including cumulative OBV on all those rows. Absolute OBV baseline changes can persist indefinitely. This sensitivity estimate does not imply corruption of every affected row. Do not train on inherited fields without resolving reset policy. No inherited feature was rewritten.

