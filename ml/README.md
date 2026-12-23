# ML preparation v1

This offline build separates predictors, historical outcomes, row indices and fitted training statistics. It fits no model. Use a single writer from the repository root and retain the original archives.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m unittest discover -s tests
.\backend\.venv\Scripts\python.exe -m ml.prepare_datasets --pilot BTCUSDT
.\backend\.venv\Scripts\python.exe -m ml.prepare_datasets --pilot 1000SHIBUSDT
.\backend\.venv\Scripts\python.exe -m ml.prepare_datasets
.\backend\.venv\Scripts\python.exe -m ml.reports
.\backend\.venv\Scripts\python.exe -m ml.verify_dataset
```

The writer validates source hashes against Spot volume, V2, Futures and label checkpoints. Each market and exchange symbol has a staged transaction with file replacement and rollback. Resume checks input, schema, code, settings and output hashes. Incremental processing replays changed symbols from their start. Reports and pooled selections must then be regenerated. Never mix output versions. Verify before consuming. The final experiment manifest binds reports to the active checkpoints. Use an independent version for a different holdout.

## Calendar contract

UTC decision timestamps are inclusive 15m close + 1 ms. Original joins are exact on market, exchange symbol, 15m, decision, side, strategy and barrier config. Neither technical nor enriched predictors contain outcome fields. USD-M contract identifiers retain their native units. Spot uses only V2 complete valid bars. A flat bar rejected by the MTF module retains other valid fields and all MTF fields are masked. Higher-timeframe clocks and auxiliary release clocks are audited against decision time. These clocks inherit [historical assumptions](../analysis/futures_features.md). A failed identity, duplicate, missing join or clock assertion stops publication.

The 12 calendar months [2025-12-01, 2026-12-01) are locked. Later rows are reserved. Only timestamps and membership counts for those periods are published here. The builder validates whole-file hashes and schemas and reads source quality and clock data. It filters outcome reads to development decisions before the cutoff minus one maximum horizon and one minute. This intentionally removes a few more decisions than an actual-end-only check. No outcome from the lock is needed. Older full-history descriptive label reports predate this lock and must not be used for tuning. Do not claim the period was never summarized in previous research.

UTC validation starts December 2019 for Spot and December 2021 for USD-M. A June/December grid permits at least 24 months from first venue history. The expanding start precedes the earliest actual observation. Late listings contribute as they become available, without a separate 24-month minimum per asset. Training includes all earlier eligible events from the common start, or the configured rolling window. All symbols in one variant share validation boundaries. Symbols with no training observations skip the split. Do not treat the first months of a later listing as a separate earlier validation period for that asset.

Every fold uses half-open decision windows, six-month validation and six-month steps. Require train label end strictly before validation start less optional safety_ms. Purging removes actual overlaps. The optional gap adds a buffer before validation. An embargo would withhold rows after validation from a later training block of the same split. No such block exists here. Validation events ending at or beyond the validation end are censored. Later folds may use earlier resolved validation events. Reserve future evaluation for a frozen model and predeclared protocol.

## Reading a partition

Variant manifests live in data/ml/<variant>/v1/<symbol>.json. Technical and enriched views use the same Futures rows, masks and target partitions within a direction. Their predictor lists differ. No Spot row supplies Futures technical inputs. All arrays use zero-based local row indices. Never stack technical and enriched targets as extra observations. Timestamps include the lock but the shared matrix ends before it. The primary targets are a prefix of the matrix. Each alternate horizon has its own prefix and separate target file. Recompute splits with walk_forward.split and refit training statistics before any alternate-horizon or strategy-specific experiment.

```python
from ml.config import DATA
from ml.dataset_builder import load
from ml.preprocessing import apply
import pandas as pd

v, symbol, fold = "spot_long", "BTCUSDT", "2025-06"
ref = load(DATA/v/"v1"/(symbol+".json"))
ix = pd.read_parquet(DATA/ref["folds"]/(fold+".parquet"))
state = pd.read_parquet(DATA/"registry/v1/selection.parquet")
state = state[(state.variant==v)&(state.fold==fold)&state.selected].set_index("feature")
assert set(state.index) <= set(ref["columns"])
idx = ix.loc[ix.role==1,"row"].to_numpy()
X = pd.read_parquet(DATA/ref["features"],columns=list(state.index)).iloc[idx]
X = apply(X,state,impute=False,scale=False)
y = pd.read_parquet(DATA/ref["targets"],columns=["primary"]).iloc[idx]
assert X.index.equals(y.index) and y.primary.notna().all()
```

Role 1 trains, 2 validates, 3 is purged and 4 is censored validation. Unresolved rows have no training role. The per-symbol comparison mask in comparison.parquet marks availability of all 50 additions. Intersect it with the same role and target eligibility on both Futures variants to compare like for like. Technical history is otherwise unrestricted. For pooled performance across symbols aggregate counts by timestamp and avoid interpreting correlated samples as independent trials.

The baseline is atr-risk-16b-v1, 1m execution, ATR14, 1.5 ATR stop, 2R first target. Separate 4, 8 and 32-bar targets retain their configuration IDs. Strategy refs preserve independent keys and point by verified outcome_row to 16-bar outcomes. Use only the specified strategy when joining. Do not feed candidate IDs, execution timestamps, masks or fold membership into predictors.

Primary maps +1, −1 and 0 to TP_FIRST, SL_FIRST and TIMEOUT. NA is excluded with exit_reason retained. Regression masks are separate. Gross and net are fractional returns, net_r_multiple is in initial risk units, MFE and signed MAE are percentages, holding time is minutes. A missing realized funding estimate leaves net quantities unavailable. See [execution and cost definitions](../labeling/README.md) for assumptions and uncertainty.

## Predictor contract and fitting

schema.json freezes ordered source names and types. feature_registry.py restricts transformations by exact names. Unknown aliases are rejected. Relative price levels use x / close − 1 in native units, price differences use x / close and the remaining allowed indicators retain their reported units. Absolute close, raw volume, OI levels, OBV, CVD, cumulative flows and raw mark/index levels are excluded. Use available return, volume ratio, delta, basis, spread, normalized flow and OI change features. All materialized predictors are float64. Only source row keys use integer milliseconds. Source nulls remain missing.

Coverage is descriptive by development year and predictor. Leading segment NA is a warmup proxy. First unavailable auxiliary history and later auxiliary NA can include mathematical warmup or zero variance. Event and structural NA counts are field-family estimates. Use the V2 source audits and per-source Futures alignment logs for rejected observations and exact causes. Do not infer exchange outages from a missing indicator. Neither calendar identifiers nor missingness flags are fitted by default. Optional flags must be explicitly selected and checked for temporal and instrument dependence. Optional median imputation and standardization use the same training state and reject missing medians. Native missing inputs remain the default.

For each variant and fold pool at most 384 evenly spaced surviving training rows per symbol. Fit statistics only on this deterministic sample. No validation outcomes enter correlation, normalization or selection. Rare event columns with any observations bypass variance, missing and correlation pruning. An entirely unseen event is not estimable. Other filters check missing fraction above 0.80, constants and variance below 1e-14. Known complementary or algebraic pairs are handled explicitly. Greedy clustering prefers lower missingness in stable schema order, using absolute Pearson or Spearman at least 0.95 on pairwise observed values. Identical paired arrays are marked duplicates. Sampled correlations and duplicate decisions need confirmation before deployment. The optional exploratory helper computes quantile-bin mutual information, univariate correlation and median drift on caller-supplied training rows only. Run drift chronologically per symbol. These are diagnostics without out-of-sample claims.

Uniqueness uses exact inclusive millisecond intervals from entry through label end within one training symbol, direction and fold. Integrate inverse concurrency over each event duration. The stored count is concurrency at entry. Optional balanced class or exponential decay weights are separate alternatives and must receive training arrays only. They are not combined. Cross-symbol dependence is not modeled.

The dashboard and reports use no locked outcomes. Selection and heatmap are pooled by variant and fold, while coverage, event counts and uniqueness are local to the chosen symbol. Counts repeated on train and validation rows such as holdout and purge totals must be counted once. The dashboard shows a bounded subset of correlations. Reported memory is process high-water working set at build time and is not additive.
