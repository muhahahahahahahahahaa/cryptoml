# Binance USD-M perpetual history

This collector uses public market data only. It has no order, account, credential, private stream or live backend integration. The Spot V2 archive is a read-only reference for basis. Futures prices, funding and metrics never come from Spot.

## Running from the CryptoML root

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.futures_update dry-run
.\backend\.venv\Scripts\python.exe -m collectors.futures_update backfill --symbol BTCUSDT --month 2024-01
.\backend\.venv\Scripts\python.exe -m collectors.futures_update backfill --symbol SHIBUSDT --month 2024-01
.\backend\.venv\Scripts\python.exe -m collectors.futures_update backfill --workers 4
.\backend\.venv\Scripts\python.exe -m collectors.futures_update recent
.\backend\.venv\Scripts\python.exe -m collectors.futures_update recover --symbol BTCUSDT --month 2024-01
.\backend\.venv\Scripts\python.exe -m collectors.futures_update verify
.\backend\.venv\Scripts\python.exe -m collectors.futures_update schedule --minutes 60
```

Use one writer. Dry-run refreshes metadata, inventories and planning reports without downloading ZIPs. Repeating backfill resumes completed months by schema, inventory ETags, cutoff and file hash. Recover forces selected partitions to recheck source ZIPs and request uncovered ranges. Recent revisits months intersecting the last two days and requests closed observations up to the server snapshot at job start. Schedule runs recent in the foreground and sleeps after completion. Stop with Ctrl+C. No permanent task is registered. Verify is offline and may rebuild derived outputs from verified raw partitions. Use backfill to refresh older published archive revisions. The default inventory lifetime is six hours. --cached-inventory explicitly reuses older inventories when resuming. Failures remain visible in manifests. A partial run does not establish complete coverage.

Network requests use timeouts, exponential retry for transport and server errors, and a bounded archive worker pool (1–8). Public REST calls share pacing of at least 720 ms per request, check used request weight and reserve capacity. Limit 499 keeps kline requests in the 2-weight tier. Funding uses limit 200 and at most seven days per request. Respect 429 and 418 cooldowns through data/futures/checkpoints/retry.json, including Retry-After. Access denials stop collection. Resolve network outages before retrying. The estimate reserves seven times the listed compressed size plus 2 GiB free headroom. Actual storage depends on coverage and Parquet compression.

## Sources and units

- [Official market data endpoints](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data) and [exchange information](https://fapi.binance.com/fapi/v1/exchangeInfo) provide contract identity, trading status, USDT margin, current filters and request weights. Store snapshots at retrieval. Historical filter validity is unknown. Never infer prior lot limits from current values.
- [1000SHIB contract specification](https://www.binance.com/en/support/announcement/detail/fa934b93fea6494fb7361d45ca7cc98a) defines 1,000 SHIB per price unit. Resolve the exact symbol, pair and underlying from the USDT perpetual inventory. Divide native trade, mark and index prices by 1,000 for SHIB comparisons. The six other accepted contracts quote one underlying unit. Preserve native volume and OI units.
- [Binance Public Data](https://github.com/binance/binance-public-data) and [USD-M archives](https://data.binance.vision/?prefix=data/futures/um/) supply monthly then daily klines, markPriceKlines, indexPriceKlines and premiumIndexKlines at 1m. Use the actual S3 inventory published by the site, monthly fundingRate files and [daily metrics](https://data.binance.vision/?prefix=data/futures/um/daily/metrics/). Each ZIP requires its published SHA-256 and a readable single CSV with valid ZIP CRC. Original ZIPs and provenance sidecars stay in archives. Corrupt payloads go to quarantine. A schema failure leaves the original file untrusted and reports the error.
- /fapi/v1/klines, markPriceKlines, indexPriceKlines (pair), premiumIndexKlines and fundingRate use bounded time ranges with inclusive endTime. Probe each first REST observation independently from onboardDate. An archive can begin later than REST. No unlimited REST depth is assumed. /fapi/v1/fundingInfo is a snapshot of adjusted instruments, not a complete historical schedule.
- The daily metrics CSV supplies sum_open_interest, sum_open_interest_value, count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio, count_long_short_ratio and sum_taker_long_short_vol_ratio. These map to OI, OI value, top accounts, top positions, global accounts and taker volume ratio. REST paths under /futures/data are openInterestHist, topLongShortAccountRatio, topLongShortPositionRatio, globalLongShortAccountRatio and takerlongshortRatio. Use 5m samples within a conservative 29-day window because the documented endpoints retain roughly a month. Do not extrapolate earlier ratios or OI.

## Storage and interpretation

Under data/futures, metadata holds current mappings, independent first observations and timestamped exchange/funding snapshots. raw, processed and quality are partitioned by type, exchange symbol and UTC year with YYYY-MM.parquet (ZSTD). The combined raw metrics source remains available beside its open_interest, long_short and taker_ratio projections. Manifests contain archive listings and derived fingerprints. Checkpoints hold source URLs, retrieval clocks, checksums, counts, schema and progress. Units are UTC milliseconds. Numeric millisecond and microsecond epochs are normalized at ingestion. ISO archive metric times are UTC.

Each month is staged and atomically replaced per file. Verified source data is retained if replacement loses previously observed times. Duplicate keys keep the first observation with counts recorded. Derived caches include upstream signatures, active contract mapping, Spot hashes, adjacent weekly inputs, previous segment state and output hashes. The Spot build fingerprint retains the former empty futures.py placeholder because Spot does not consume this new module.

Trade candles pass the V2 USD-M gate, quote taker checks, listing and closure gates. Flat valid prices remain observations. Mark and index use positive OHLC bounds without activity requirements. Premium is a signed dimensionless series. Invalid observations remain in raw storage and are excluded from valid processed series. New segments start after discontinuities. Funding preserves event timestamps, reported interval hours where present and elapsed hours separately. Eight hours is only a REST gap probe threshold. No synthetic event or interval is added.

Aggregate UTC minutes into 5m, 15m, 30m, 1h, 4h, 1d, Monday weeks and calendar months. Use first open, highest high, lowest low, final close and summed quantities. Only closed buckets with exactly the expected valid minutes are complete. Partial buckets carry a false completeness flag and null aggregate values. Completely absent buckets remain absent. Counted aggregate coverage is over observed buckets. Minute gap reports expose missing source spans.

Event time is the inclusive price close, metric timestamp or funding settlement. Estimated historical availability is price close + 1 ms, settlement + 1 ms, and metric timestamp + 5 minutes. These are modeling assumptions. Retrieval time is provenance only. The basis table has no funding or ratio join. For later joins align searches backward on availability within an instrument, rejecting future events and ages above the explicit caller-supplied freshness bound. Use a bound shorter than one sample interval to exclude stale metrics. Never project realized funding before settlement.

For basis require exactly matching minute availability and verified, valid Spot observations. Let F, M and I be normalized trade, mark and index close, S be Spot close. Store F − S and 100(F − S)/S, and M − I and 100(M − I)/I. Missing counterparts remain null. A Spot history ending before Futures will reduce overlap. No Spot redownload is performed.

## Reports

The eight futures_ CSVs in reports cover instrument mapping, source availability, downloads, per-month quality, coverage, missing intervals, metric coverage and monthly basis statistics. Coverage uses intervals between the verified source start and the collection cutoff for observed months. Before-source periods and failed whole archives must be examined separately through availability and download manifests. Funding has no fixed expected count. Metrics columns have independent null counts. Per-source archive request durations can overlap. Local REST payload digests are not exchange-signed archive checksums. Numeric counts and comparison spreads describe observed history only.


## Verified snapshot

The last minute in the initial verified snapshot opened at 2026-12-18 02:51 UTC. At that cutoff, 24,423,381 valid trade candles had 24,401,805 synchronized Spot matches. The missing BTC minute at 2019-09-08 19:00 UTC returned no REST row. XRP at 2023-11-30 12:35 UTC reported taker buy quantity above total volume in the public REST response. Preserve both exclusions. The remaining feeds have independent coverage limits, particularly top-trader ratios. For an offline SHA-256 and CRC recheck run ` .\backend\.venv\Scripts\python.exe -m collectors.futures_verify --archives`. Historical figures are a snapshot, not a guarantee of later coverage.
