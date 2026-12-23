# CryptoML development instructions

Read [PROJECT_GOALS.md](PROJECT_GOALS.md) before changing CryptoML. It defines the supported markets, symbols, configurable timeframe hypotheses, output contract, validation requirements and roadmap. Work only on the requested task. A roadmap item does not authorize implementing it or rewriting data.

These instructions apply throughout the repository. Preserve applicable subdirectory instructions. In particular, read [frontend/AGENTS.md](frontend/AGENTS.md) and the relevant installed Next.js guidance before writing frontend code. Keep its generated blocks intact.

## Product boundaries

- Build local decision support and paper trading for Spot and USD-M Futures day trading. Never add automatic order execution, real-money orders or an exchange order submission path. Keep simulated orders and balances isolated from live accounts.
- Never emit a naked Spot SHORT. Reject simulated Spot sales exceeding verified available holdings. Support HOLD, WAIT and NO TRADE explicitly. Explain abstentions, expiration and invalidation.
- Use configurable risk controls and the complete decision output contract in PROJECT_GOALS.md when implementing signals. Treat thresholds and timeframe roles as research hypotheses. Never present uncalibrated scores as probabilities or fabricate confidence, costs or forecasts.

## Data and feature integrity

- Separate Spot and Futures datasets, identifiers, caches, checkpoints, labels and reports. Preserve existing Spot paths. Key new work by venue, market, instrument and timeframe. Verify exchange-specific Futures mappings, contract multipliers and point-in-time metadata before conversion, sizing or evaluation. Fail closed on missing or conflicting metadata.
- Preserve the original 74 feature columns and the subsequent 50 columns. The current baseline is 124 ordered fields. Preserve names, types, meaning, values, nulls, timestamps, row counts and order when extending the schema. Append new fields through a documented migration. Keep historical Parquet and short CSV outputs compatible with their own original inputs.
- Never fabricate missing candles, forward-fill across invalid boundaries, or silently discard rows. Retain raw sources. Report gaps and exclusions separately. Reset rolling and recursive state, ATR, pending events and stream context at gaps, invalid rows and instrument changes. Keep unavailable values distinct from zero.
- Use only information available at decision time. Use closed candles for features, including higher timeframes. Align by availability time using backward as-of joins within the correct market and instrument. Check receipt delays, freshness and boundary gaps. Never join by future close, nearest future row or an unfinished candle.
- Use pivot confirmation time, never backfill the origin. Do not use negative shifts, centered windows, full-history normalization, future-derived labels or retroactive event edits in features. Keep future outcomes in separate labeling and evaluation paths.
- Do not redownload, migrate, clean or overwrite historical datasets for documentation or unrelated tasks. For requested migrations, test first, pilot a small dataset, check disk space, stage outputs, verify original fields and new results, and publish via atomic replacement with rollback. Do not replace working outputs if verification fails.

## Evaluation and simulation

- Implement Triple Barrier labeling separately from inference. Track label end times, timeouts and ambiguous TP/SL ordering. Inspect observed intrabar data and explicitly handle unresolved ordering. Do not infer a favorable fill from OHLC alone.
- Include fees, spread, slippage and applicable funding in net performance and risk/reward. Document fill timing and assumptions. Verify contract units, position size, notional, margin and liquidation inputs before showing Futures estimates.
- Use chronological walk-forward splits, purge overlapping labels across boundaries and embargo when needed. Fit preprocessing, feature selection, models and probability calibration within the appropriate training periods. Do not randomly split time-series rows. Lock the final test period before tuning and leave it untouched until final evaluation.
- Test probability calibration and report observed support, uncertainty and NO TRADE coverage. Never interpret pattern counts, trend strength or zone strength as TP-before-SL probabilities.

## Engineering and checks

- Target Windows 11, Intel Core i5-9300H, 16 GB RAM and GTX 1050 3 GB. Use the existing backend/.venv Python environment from the project root. Use bounded chunks, projected columns and one dataset at a time for large histories. Support CPU execution. Do not assume a large GPU.
- Keep incremental and full results identical. Carry exact state between chunks. Validate checkpoint identity, configuration, schema, timestamps and source freshness before resume. Never reuse stale state.
- Preserve the separate Next.js frontend, FastAPI backend and research modules. Keep components and functions in clearly named, focused files consistent with the existing layout. Keep long-running research jobs separate from request handlers.
- For feature or model changes, test prefix invariance, future mutation, invalid boundaries, confirmation timing, chunk and incremental equivalence and applicable schema preservation. For simulation changes, test cost accounting, ambiguous fills, abstentions, Spot inventory limits and separation of paper trades.
- Select checks relevant to the actual change. Run Python tests from the root with `.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis`. See [README.md](README.md) for existing verification commands. Distinguish verification from commands that regenerate files. Documentation-only tasks require no dataset rebuild.
- Update the documented status when capabilities change. Report what changed, what was actually tested, important assumptions and remaining limitations. Distinguish real data from synthetic testing and planned work from completed features.
