# Offline classifiers · baseline_v1

Run one writer at a time from the repository root. Only trust artifacts from verified checkpoints. Never deserialize external joblib files. The experiment is isolated from API routes, portfolios and live execution.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m unittest discover -s tests
.\backend\.venv\Scripts\python.exe -m ml.train_baselines --pilot
.\backend\.venv\Scripts\python.exe -m ml.training_reports --pilot
.\backend\.venv\Scripts\python.exe -m ml.train_baselines
.\backend\.venv\Scripts\python.exe -m ml.verify_training
.\backend\.venv\Scripts\python.exe -m ml.training_reports
```

The training command also resumes a stopped run. The reports command verifies the full run first. Use the optional --partial report flag to inspect existing completed checkpoints only, published separately in reports/training_partial. The pilot uses only BTCUSDT Spot for the first development split and publishes under reports/training_pilot. Final reports go directly in reports. The three reporting modes never pool pilot and primary predictions.

## Boundaries and lineage

The frozen [ML dataset](../README.md) supplies the 44 expanding folds. Training reads development-only feature matrices, baseline targets, comparison masks, training uniqueness, role indices and selection metadata. Registry hashes are checked against the ML experiment manifest and partition checkpoints. The reader skips timestamps.parquet and never opens raw outcomes, the final 12-month archive or later rows. Only the prior dataset version's development side is used. The first locked timestamp is 2025-12-01 UTC. Do not use earlier full-history summaries to choose parameters.

TP_FIRST = 0, SL_FIRST = 1, TIMEOUT = 2. Each estimator's classes_ determines its probability ordering. The sum tolerance before numerical renormalization is 1e-6. Missing labels cannot enter either role. Entry must follow availability and the training end of every label precedes validation. Decisions in validation must resolve inside the outer window. Only disjoint outer-validation predictions are saved. No early stopping, calibration, hyperparameter search or regression. All outcomes use the baseline 15m ATR14 / 1.5 ATR / 2R / 16-bar settings and 1m execution, config atr-risk-16b-v1.

## Registered runs

* Primary trains five models unweighted per original split. Each is pooled across available symbols in one market, direction and variant. No shortened histories. The frozen training-only selection is reused without consulting validation. Final development folds additionally audit 10,000 and 50,000 evenly spaced training rows against the original stratified sample of up to 2,688 rows. Differences include the change in sampling scheme. Jaccard and changed names are descriptive only.
* Matched runs use the same five models on each of the 32 Futures variant-folds after applying the full enrichment eligibility mask to both roles. Exact ordered training and validation hashes must agree within each side. Feature selection is recomputed on up to 2,688 matched training rows. Technical predictors remain identical and the enriched variant appends retained additional fields. In the initial fold the matched training universe can include fewer assets than validation. Compare the incremental loss within these pairs. Maximum-history comparisons show performance under actual source availability.
* Weighted runs use only logistic regression for the final development fold of each variant. Normalize the aligned training uniqueness by its fold mean. This changes the effective class and time distribution and can change the meaning of raw probabilities. Validation retains the original unweighted distribution. Compare to the corresponding unweighted logistic run and the unweighted prior.

See ml/models for full constructor defaults. All use seed 9300 and CPU with at most four estimator threads. Inputs are checked against float64 within 1e-6 relative and 1e-12 absolute tolerance. Logistic regression imputes full training medians and uses training mean and population standard deviation after imputation. It uses multinomial L-BFGS and logs iteration count and convergence. Trees handle missing values natively. The prior reflects actual training class frequencies. Joblib bundles record ordered features, class mapping, fitted estimator, signature and any logistic preprocessing. Model, metrics, importance, predictions and per-run checksum are staged together with rollback. A different code, package or experiment fingerprint invalidates reuse. Failure traces are under logs. CPU percentage is process CPU time divided by wall time and may exceed 100. Sampled peak RSS includes the current loaded fold. Training seconds exclude feature loading. Peak memory outside the sampling interval may differ.

## Evaluation

All skill metrics are development diagnostics. Negative improvements are retained. Multiclass log loss uses the natural logarithm and a 1e-15 floor. Brier sums the three squared class errors per row and averages rows, range 0 to 2. Brier skill is 1 minus model score divided by reference score. Positive loss difference means reference minus candidate. Matched deltas use technical minus enriched. Report pooled OOF metrics separately from equally weighted fold metrics. Macro F1 and balanced accuracy are NA with missing actual classes. Undefined one-vs-rest AUC and average precision are NA. A missing prediction class yields undefined precision.

Reliability uses [0,0.1), …, [0.9,1] and deduplicated quantile edges. The gap is prediction minus observed frequency. Class ECE uses weighted absolute fixed-bin gaps. Overall ECE compares top confidence with correctness. Bootstrap intervals are paired 2.5% and 97.5% percentiles over 1,000 resamples of synchronized UTC blocks of 1, 7 and 28 days. Time blocks stay intact across symbols. Results can depend on the chosen block duration and are exploratory. A prior improvement is not evidence of positive trading returns.

Logistic coefficients are by class on standardized inputs. Tree gain is total gain, with split counts from LightGBM and XGBoost. CatBoost reports PredictionValuesChange. Relative importance normalizes absolute coefficients averaged across classes or tree scores within a model. Permutation diagnostics swap the same symbol's matching minutes between two consecutive seven-day blocks over at most the first 14 days. Only the three highest training-importance columns are tested. No permutation result feeds back into training. Feature importance is descriptive. Correlated predictors can substitute for each other.


## Relocating baseline_v1

Run `.\backend\.venv\Scripts\python.exe -B -m ml.resume_audit` from the new root before resuming. This checks the frozen development files and all four outputs per checkpoint. Pilot runs are counted separately. The loader resolves project-relative keys and absolute keys under the current or original Temka project root locally. Partition entries stay relative to data/ml. Keep manifests byte-for-byte intact.

The compatibility table in ml/relocation.py pairs two exact reviewed file hashes with their pre-migration hashes for identity only. Other edits, including line ending changes, and dependency changes can change the signature. Investigate mismatches or orphan outputs before resuming. Never update hash pairs just to force a match.
