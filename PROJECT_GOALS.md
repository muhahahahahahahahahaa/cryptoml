# CryptoML project goals

CryptoML is a local AI-powered cryptocurrency decision support project for Spot and USD-M Futures day trading. The target product helps a person evaluate a possible trade, understand its risks and decide when to abstain. It supports research and simulated paper trading only. Never execute orders automatically or submit real-money orders.

[Development instructions](AGENTS.md) govern changes. [README](README.md) describes the existing local tools. The requirements below describe the target system. The status section distinguishes what currently works.

## Markets and timing

Canonical research symbols are BTCUSDT, ETHUSDT, BNBUSDT, SOLUSDT, XRPUSDT, DOGEUSDT and SHIBUSDT. Keep Spot and Futures data, state, labels, results and paper portfolios separate. A canonical symbol is not a contract ID. For each Futures venue and effective date, verify the exchange-specific mapping, multiplier, quote and settlement assets, price and quantity units, tick and lot sizes, minimum notional, trading status and applicable margin rules. Retain the source and effective time. If verification fails, show the reason and abstain. Never substitute Spot candles for missing Futures history.

| Timeframe | Initial day-trading hypothesis |
|---|---|
| 15m | Detect entries and set the primary decision clock |
| 30m | Confirm the setup |
| 1h | Establish the main trend |
| 4h | Provide higher-timeframe direction |
| 5m | Optionally refine entry timing |
| 1m | Reconstruct intrabar paths and evaluate simulated execution |

These roles are configurable hypotheses. Compare alternatives using chronological backtesting before adopting them. Preserve 1d, 1w and 1M for existing research. Keep 1m (minute) distinct from 1M (month, stored as 1mo on Windows).

At a decision time, use only information already available. For example, at 10:15 UTC the latest eligible hourly candle ends at 09:59:59.999 UTC if already received. The candle beginning at 10:00 is still forming. A later 5m confirmation creates a later decision. Never move it back to the 15m setup. Use 1m outcomes after a decision only for labeling and simulation.

## Decision output contract

Each result must identify venue, market, canonical and exchange symbols, decision time, data cutoff, configuration and model version where applicable. Include units and distinguish measured data from estimates.

| Group | Required output |
|---|---|
| Decision | Market direction and one of LONG, SHORT, BUY, SELL, HOLD, WAIT, NO TRADE |
| Entry and exits | Entry price and entry zone, Stop Loss, Take Profit 1, 2 and 3, signal expiration |
| Exposure | Position size in asset units or contracts, position notional value, configurable risk amount, risk/reward ratio with target and cost assumptions |
| Futures risk | Margin requirements and liquidation risk with leverage, margin mode and applicable contract assumptions |
| Costs | Estimated trading fees, spread, estimated slippage and applicable funding costs over the expected holding period |
| Forecast | Calibrated TP-before-SL probability for a named target and horizon, expected net return after costs, expected holding duration |
| Explanation | Signal explanation, supporting evidence, uncertainty, signal invalidation conditions and reasons for abstention |

Spot BUY increases inventory. Spot SELL can only reduce verified available inventory. Never generate a naked SHORT for Spot. LONG and SHORT express Futures exposure. HOLD maintains an existing simulated position. WAIT means a specified condition is pending. NO TRADE is a valid, explainable decision, including when inputs are stale, risk limits fail or a setup lacks supporting evidence.

Use null and a reason for unknown or inapplicable fields, including trade levels for an abstention. Never fabricate prices, confidence scores or probabilities. A detector score is not a probability. Do not invent a trade to fill the output contract.

## Research and evaluation requirements

- Make risk budgets, exposure limits, sizing, leverage, loss limits, targets, holding horizon and expiration configurable. Respect market-specific precision, account constraints and verified contract multipliers. Recheck risk after rounding. Reject infeasible simulated positions.
- Support Triple Barrier labeling with favorable, adverse and time barriers. Record entry assumptions, direction, target, stop, deadline, label end time and outcome. Keep labels and future returns out of model inputs.
- Simulate executable timing and account for trading fees, spread, slippage and Futures funding without double counting. Record missing cost inputs. Separate expected costs available at decision time from realized costs used for evaluation.
- If TP and SL are touched in one candle, use finer observed data when available. If the order remains unknown, mark it ambiguous, apply a declared conservative or exclusion policy and report sensitivity. Never assume a favorable order.
- Reserve an untouched chronological final test period before model selection. Use chronological walk-forward validation on earlier periods. Purge overlapping label windows across splits, apply a suitable embargo where needed, and fit transformations, models and calibration using only eligible earlier data.
- Evaluate out-of-sample probability calibration by target, market and horizon using reliability plots and metrics such as Brier score. Report cost-adjusted returns, drawdown, sample size, coverage and abstentions. Freeze decisions before final evaluation. Do not tune against the final period.

## Implementation status as of 2026-12-18

| Area | Verified scope or remaining work |
|---|---|
| Local market display | FastAPI and Next.js display Binance Spot prices and candlesticks over REST and WebSocket. Live chart updates do not establish feature availability. |
| Historical inputs | Seven Spot symbols × nine intervals, 63 full Parquet datasets with 38,744,492 rows and 63 separate shorter CSV samples. USD-M history is verified separately below. |
| Feature pipeline | The first 74 fields comprise 10 market fields, 29 outputs from 20 indicators, 10 training features and 25 candlestick flags. Market structure adds 20 fields and support/resistance adds 30, for 124 total. Preserve all 124 in order. |
| Data quality | Audits and cleaning tools exist. The [quality report](reports/sr_data_quality.csv) identifies 888 discontinuities, 66,566 timestamp-invalid rows and 1,098,889 structure-invalid rows including the timestamp-invalid subset. These counts overlap. The history is not gap-free. |
| Research engines | [Candlestick](analysis/candlestick.md), [market structure](analysis/market_structure.md) and [support/resistance](analysis/support_resistance.md) have causal implementations and tests. USD-M 15m research uses separate verified Futures OHLCV. Audit legacy indicator state across gaps before using it for training. |
| [Multi-timeframe research](analysis/multi_timeframe.md) | Verified seven Spot 15m datasets with 1,954,364 rows and 196 columns. USD-M 15m decisions use closed 30m, 1h and 4h Futures sources. |
| [Chart patterns](analysis/chart_patterns.md) | 20 causal rules on four Spot intervals. Verified 28 chart datasets and seven 226-column 15m research datasets. The indicator discontinuity audit identified persistent OBV offsets. Resolve inherited state before training. |
| Planned capabilities | Trade-level order-flow studies, margin and position sizing, portfolio backtesting, calibrated AI forecasts and paper trading remain roadmap work. Existing files or feature names alone do not demonstrate these capabilities. |

## Development roadmap

1. **Establish trustworthy inputs.** Preserve the Spot baseline, audit boundary resets and availability times, verify Futures instruments and build separately validated histories with funding and margin metadata.
2. **Build causal research snapshots.** Join confirmed timeframes at each decision clock. Test missing inputs, stale feeds, late confirmations and exact time boundaries. Add further research features only in scoped changes.
3. **Implement risk and simulation.** Define configurable risk and cost models, Triple Barrier labels, ambiguous intrabar handling and realistic entry timing. Verify them with deterministic cases before comparing strategies.
4. **Validate hypotheses and models.** Establish baselines, compare timeframe roles through purged walk-forward evaluation, calibrate probabilities and assess the frozen system on the reserved final period.
5. **Deliver decision support and paper trading.** Present the full output contract locally, log decisions and invalidations, and reconcile paper outcomes against estimates. Keep live order submission outside the project.

Target hardware is Windows 11, Intel Core i5-9300H, 16 GB RAM and GTX 1050 with 3 GB VRAM. Maintain a CPU-capable path and use bounded memory throughout.

## Version 2 quality and segment resets

The [v2 policy and verification guide](analysis/data_quality.md) covers 63 Spot files, 28 chart feeds and seven 15m MTF and research outputs. The continuity build was verified separately under data/v2. Application defaults still use the original datasets. Review minute coverage exclusions and inherited pattern-specific flat resets before promotion.

## Advanced Volume research

The [V2 volume engine](analysis/advanced_volume.md) adds 40 fields to seven separate 266-column 15m research files and produces 28 independent Spot volume datasets. See [offline examples](reports/volume_examples.html). Profiles approximate volume at price using minute OHLCV. Live consumers remain unchanged.

## Binance USD-M perpetual history

The [Futures collector and validation guide](analysis/futures.md) covers public-only history, Spot separation, UTC availability, multiplier normalization, recovery and offline verification. Seven contracts have real validated history under data/futures. See [coverage](reports/futures_coverage.csv) and [unavailable or rejected intervals](reports/futures_missing_intervals.csv). Spot features and live backend defaults are unchanged. Historical contract filter regimes remain future work.

## USD-M Futures feature research

The [offline feature pipeline](analysis/futures_features.md) covers seven perpetual contracts and 1,628,218 complete 15m observations under `data/futures/v2`. The native research files use 266 Futures technical fields. Enriched files preserve them and add 50 fields for 316 total. Inspect [eligibility](reports/futures_research_eligibility.csv), [coverage](reports/futures_feature_coverage.csv) and [sampled examples](reports/futures_analysis_examples.html) before selecting a research subset. Availability delays are assumptions. These offline products do not change Spot datasets, backend defaults or trading behavior.

## Offline trade labels v1

The [labeling guide](labeling/README.md) documents the 12 independent entry rules, experimental barriers, cost scenarios, missing data, execution clocks, join keys and reproduction commands. All seven Spot long and seven USD-M long/short histories passed partition verification. Four horizons cover 20,825,560 baseline labels. Separate 16-bar rules produced 2,774,864 hypothetical strategy observations. These labels overlap. No model was fit and no portfolio performance was evaluated. Keep outcomes outside feature discovery and purge overlapping end times before subsequent research.

See the [statistics](reports/triple_barrier_statistics.csv), [cost impact](reports/trade_cost_impact.csv), [ambiguity sensitivity](reports/ambiguous_trades.csv) and [offline sample viewer](reports/trade_label_examples.html). Historical fills and costs remain assumptions. Live application behavior is unchanged.

## Offline ML datasets v1

The [preparation guide](ml/README.md) documents five logical variants, frozen feature definitions, separate horizon targets, strategy references, training-only preprocessing and shared UTC walk-forward splits. All 14 market/symbol partitions and 44 pooled fold selections were verified. The 16-bar development labels cover 1,566,517 Spot long, 1,353,999 USD-M long and 1,353,873 USD-M short resolved decisions. Technical and enriched views share those USD-M outcomes.

The final test window is frozen at [2025-12-01, 2026-12-01) UTC. Later observations are reserved. No locked targets were evaluated during ML preparation. Earlier descriptive label summaries covered full history and must stay out of tuning. No model has been trained. See the [offline dashboard](reports/ml_dataset_dashboard.html), [split report](reports/ml_fold_summary.csv) and [leakage audit](reports/ml_leakage_audit.csv).

## Calibration and expected value research · calibration_v1

The development-only BTCUSDT pilot and full primary and matched evaluations are available. See the [runbook and assumptions](ml/calibration/README.md), [offline dashboard](reports/calibration/full/calibration_dashboard.html) and [research findings](reports/calibration/full/FINDINGS.md). These are overlapping candidate diagnostics. Keep the final holdout and all subsequent data isolated. The next research question is whether a frozen decision rule survives symbol and time concentration checks in a development-only non-overlapping simulation. No trading integration is authorized.


## Development portfolio simulation · backtest_v1

[Reproduction and accounting](backtesting/README.md) · [Research findings](reports/backtesting/full/FINDINGS.md) · [Offline dashboard](reports/backtesting/full/backtesting_dashboard.html)

Completed development-only primary EV audit, replay of frozen fold models on the pre-lock decision clock, BTC pilot, portfolio simulations, cost and timing stress, synchronized daily resampling and independent daily reconciliation. Mixed-unit EV ranking remained negative while like-unit ranking was positive. Spot A/B merit further development checks. Short and combined simulations lost money. Keep the final holdout and later data isolated. Historical execution and margin assumptions are approximate. No live integration.

## Strategy Validation V1

[Research protocol and PowerShell commands](strategy_validation/README.md)

Investigate signal decay, adaptive EV thresholds and cost sensitivity using only frozen development data before 2025-12-01 UTC. Keep the final holdout locked pending independent review. Outputs go to reports/strategy_validation/full.

## Model Retraining Research V2

[Spot Long protocol and PowerShell commands](ml/retraining/README.md)

Development-only comparison of frozen CatBoost, three rolling windows, expanding time decay and two net regressions. V1 references and the locked period are preserved. Only use verified reports from reports/retraining_v2/full. No candidate has been promoted.

## Dynamic TP/SL Research V1

[Frozen entry study, execution assumptions and PowerShell commands](research/exits/README.md)

Compare exits on four frozen Spot Long streams. Keep matched candidate measurements separate from portfolio results. See reports/exit_research_v1/full. Development only, through 2025-11-30 UTC. No retraining or live execution.

## Combined Exit Research V2

[Factorial design, chronological selection, risk conventions and commands](research/combined/README.md)

Four frozen Spot Long entries, sixteen exit policies and nine execution conditions. Development-only outputs in reports/exit_research_v2/full. The final holdout remains locked.

## Spot live research V1 — 2026-12-21

[Live судалгааны төлөв, командууд](paperlab/README.md). Нийтийн долоон Spot хос, 1m гүйцэтгэл, 15m шийдвэр, 30m/1h/4h орчин, 266 багана, хөлдөөсөн M0 ба M3, 6 тусдаа виртуал данс, зөвхөн унших v1 API. data/live дотор 2026-12-01 UTC-ээс хойших лаагаар халаана. Хаалттай хугацаа, өмнөх судалгаа, Futures болон frontend хэвээр. 503 ширхэг 4h бар болон E3-ийн өмнөх 30 хоногийн EV түүх бүрдэх хүртэл бодит урсгал дээрх гүйцэтгэлийн үнэлгээ хүлээгдэнэ. Виртуал дүн нь хөрөнгө оруулалтын баталгаа болохгүй.

## Live readiness audit
[Audit and manual rollout](reports/live_readiness_audit/FINDINGS.md) — M0/M3 SHADOW_ONLY. Keep the 503-bar floor. System Health reports E1 and E3 independently after manual rollout.
