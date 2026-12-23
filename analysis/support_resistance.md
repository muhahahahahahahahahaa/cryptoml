# Closed-candle support and resistance

The first 94 feature fields are inputs. Only UTC open and inclusive close times, OHLCV, swing_high, swing_low, last_swing_high and last_swing_low enter this layer. The extra 30 fields describe the state at the close of that row. They are experimental measurements, not recommendations, calibrated probabilities or backtested parameters.

## Configuration

| SRConfig option | Default | Use |
|---|---:|---|
| atr_period | 14 | Warm-up and Wilder smoothing |
| zone_half_width_atr | 0.25 | Half-width multiplier |
| merge_distance_atr | 0.50 | Maximum pivot-to-center distance |
| breakout_buffer_atr | 0.15 | Buffer outside a zone |
| minimum_touches | 2 | Required contacts for display and breaks |
| touch_cooldown_bars | 5 | Minimum difference of accepted contact indices |
| retest_window | 20 | Inclusive bars following a break |
| false_breakout_window | 5 | Inclusive bars following a break |
| max_active_zones | 64 | Pool size per stream, both sides combined |
| expire_bars | 500 | Idle lifetime in bars |
| recency_bars | 100 | Recency half-value in bars |
| weights | .30, .20, .15, .15, .20 | Touch, rejection, volume, recency, pivot evidence |

Use one configuration per timeframe. The daily and 1m settings are independent. Set CONFIGS in collectors/sr_features.py for persistent batch overrides. Pass an SRConfig instance or an interval-to-SRConfig mapping to SRStream. The interval keys are 1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w, 1M. The filesystem alias for 1M is 1mo.

## Order of operations

1. Validate time with analysis.candlestick.timestamps. The weekly origin is Monday 00:00 UTC and monthly bounds follow the calendar. Reject unfinished, misaligned, duplicate or backward bars and invalid OHLCV. A gap starts a fresh segment. All local state except the unique ID sequence is reset. No row is dropped or fabricated. Compute true range as max(H−L, |H−previous close|, |L−previous close|), starting at H−L. ATR and volume baseline use running means through N observations, then Wilder smoothing. No zone output or pivot seeding before N valid consecutive observations. ATR is independent of the legacy atr_14 column.
2. Expire a zone if the number of bars since its last accepted interaction exceeds expire_bars. Price intervals are closed intervals [center−half, center+half]. Calculate every break against the existing geometry and prior touch count, using the current closed bar's ATR. No incoming pivot can cancel an event.
3. A qualified resistance breaks when close > upper + buffer × ATR. A qualified support breaks when close < lower − buffer × ATR. Flip its role immediately, retaining ID, evidence and geometry. Do not count a touch on this break in the old role. One zone may trigger once per row. The same direction needs a subsequent role change first. Different zones may trigger together.
4. On bars 1 through false_breakout_window, a close through the opposite buffered edge restores the original role. Record false_breakout after a resistance break or false_breakdown after a support break on that later row only. This replaces an opposite break event for that zone on that row. Later opposite breaks start new episodes. Through retest_window the first subsequent range intersection closing above the new support upper edge or below the new resistance lower edge counts as a support_retest or resistance_retest. A retest may later fail. No earlier row changes.
5. A contact requires a range intersection following a non-intersection and cooldown since the previous accepted contact. Remaining in a band cannot accumulate ordinary touches. A confirmed pivot is separate evidence and can add a contact after cooldown even if its confirmation candle is not inside. The last interaction time advances on accepted touches, retests, role changes and merged pivots.
6. Use only a confirmed flag equal to 1 and its associated last_swing price. The stored level is not repeatedly seeded. Process lows before highs. A low proposes support, a high proposes resistance. Merge the proposal into the nearest same-role cluster within merge_distance_atr × current ATR. Ties favor smaller ID. With no match create a zone at that level with one touch. On merge adjust the center by (pivot−center)/new pivot count and reset the half-width to zone_half_width_atr × ATR. While monitoring a break the band remains frozen, though pivot evidence can accumulate. There is no global reclustering. Overlap alone never erases two established identities. If full, evict the least recently interacted zone, then the lower prior strength, then the smaller ID. Age is current segment bar − birth bar.
7. Rank qualified zones by absolute center distance, then ascending ID. A support is eligible at or above its lower edge and resistance at or below its upper edge. Inside a zone, its stored role is retained. A close just outside the wrong edge can temporarily hide the level without triggering a buffered break. Distinct overlapping supports and resistances can both be present.

## Strength and fields

At an accepted contact, rejection = max(0, role × (close − center) / ATR), with support role +1 and resistance −1. Relative volume is current volume divided by the preceding local volume baseline. Use only observations known at contact close. Transform each by x/(1+x) and update their arithmetic means over contacts. No later excursion is credited to an earlier candle.

Strength is the normalized nonnegative weighted mean of

- touches / (touches + minimum_touches)
- mean transformed rejection
- mean transformed relative volume
- recency_bars / (recency_bars + bars since interaction)
- confirmed pivot count / (confirmed pivot count + 1), a repeated structural evidence measure.

Each component is bounded by 0 and 1. Scores are recomputed at the end of the bar. The event log records the score before end-of-bar rescoring, including zero for a new zone. The feature columns use the updated score.

Each side has three ranked center prices, three strengths, and three signed distances = 100 × (close − center) / close. A positive value places the close above the center. Width is the full upper−lower price interval in quote units. Touch count, width and near flags refer only to rank 1. Unavailable ranks and unavailable width or count are null. Near is 1 when the close is in the nearest band. On ready rows, near and event flags are 0 in the absence of a match, 1 for any match. The eight flags use nullable Int8 and touches use nullable Int32. Invalid rows and ATR warm-up have all 30 values missing.

## Streaming and restart

```python
import json
from analysis.support_resistance import SRConfig, SRStream

settings = {"15m": SRConfig(minimum_touches=2), "1h": SRConfig(expire_bars=300)}
stream = SRStream("BTCUSDT", "15m", settings, market="spot")
features, log = stream.update(closed_rows, events=True)
saved = json.dumps(stream.snapshot(), allow_nan=False)
restored = SRStream("BTCUSDT", "15m", settings, market="spot")
restored.restore(json.loads(saved), expected_timestamp=int(closed_rows.close_time.iloc[-1]))
next_features = restored.update(next_closed_rows)
```

Use one instance for each market, symbol and interval. Futures inputs must first use the same units and have their own confirmed structure flags and levels. The bundled files and reports are Binance Spot. Futures compatibility was tested with synthetic input only. Submit only new closed rows, in order. The upstream structure stream must also be resumed consistently. State includes identity, schema version, configuration hash, last open and close, recursive averages, ID sequence and zone state. After corrections replay from an earlier valid snapshot or segment boundary.

## Batch storage and verification

Run the commands in README.md. The batch reader processes one series at a time with bounded blocks. Numba compiles the sequential recurrence on first use. Runtime scales with rows × active capacity. The migration stages outputs and checks every original field, performs a 90,001-row replay after a 65,536-row write, checks final state and validates report keys, event times, boundaries and counts. The read-only verifier uses a third chunk size of 110,003. Short CSVs start independently and have different warm-up from full Parquet histories. Never concatenate the CSV and Parquet copies for statistics.

Rerun collectors.resume_sr to continue the batch. Completed datasets are reused only if schema version, identity, configuration, input sizes and modification times and the staged file SHA-256 digests match reports/.sr-progress.json. In-progress datasets restart from the beginning. Use a local hard-link-capable volume and one writer. A verification failure leaves working files unchanged. Each replacement is atomic, with rollback on normal publication errors. An abrupt power failure during final publication is not a multi-file transaction. Keep backups and avoid editing inputs during processing.

- reports/sr_data_quality.csv assigns one primary invalid reason in priority order: timestamp, non-increasing, nonfinite, nonpositive price, invalid OHLC, flat range, negative volume, zero volume. A flat zero-volume bar is counted once as flat. Timestamp discontinuities are counted separately. Valid counts include warm-up.
- reports/sr_statistics.csv covers full Parquet history. Coverage is the percent of valid bars with at least one ranked zone. Average strength and independent touches use the nearest observed zone per side, giving two observations if both exist. Counts refer to individual zone events, not binary candle sums. Role reversals include false-break reversions. Processing seconds are per series including staging and replay, excluding the global audit and publication. Peak MiB is process high-water memory so far.
- reports/sr_events.parquet keys zones by symbol, timeframe and zone_id. Times are UTC milliseconds. created_at is the creation close, open_time and close_time identify the event bar, break_time identifies the originating break when tracked (0 when absent). Role is post-event. The log includes creations, merges, contacts, break and failure events, retests, idle expiry and capacity eviction. Segment resets clear state without individual expiry events.

Rerun the SR migration to refresh the reports after rebuilding the feature pipeline.

