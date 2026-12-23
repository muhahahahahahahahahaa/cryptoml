# CryptoML

Төслийн үндсэн хавтаснаас хоёр PowerShell терминал нээнэ.

## Backend (FastAPI)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --port 8000
```

Шинээр суулгах бол эхлээд backend хавтас дотор `python -m venv .venv`, дараа нь `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` ажиллуулна.

API баримт бичиг http://127.0.0.1:8000/docs

- GET /api/quotes — долоон койны 24 цагийн мэдээлэл
- GET /api/candles?symbol=BTC&interval=15m — лааны өгөгдөл. 1m, 5m, 15m, 30m, 1h, 4h, 1d, 1w, 1M дэмжинэ. 1m нь минут, 1M нь сар.
- routes хавтсанд хүсэлт хүлээн авах функцууд, services хавтсанд Binance холболт болон өгөгдөл хөрвүүлэх функцууд бий.

## Frontend (Next.js)

```powershell
cd frontend
npm.cmd run dev
```

Шинээр суулгах бол frontend хавтас дотор эхлээд `npm.cmd ci` ажиллуулна.
Терминалд гарсан Local хаягийг нээнэ. Next.js /api хүсэлтүүдийг FastAPI руу дамжуулна.
Backend өөр хаягтай бол frontend/.env.local файлд BACKEND_URL тохируулж Next.js-ийг дахин асаана.

Компонентууд src/components, өгөгдөл шинэчлэх код src/hooks/useMarket.ts дотор бий.

## WebSocket

Next.js нь /api/live?symbol=BTC&interval=15m холболтыг FastAPI руу дамжуулна. Серверийн нэг процесс бүх хэрэглэгчид зориулж Binance-ийн trade, ticker, kline сувгуудыг нэг холболтоор хүлээн авна. Сүүлийн хэрэглэгч гарахад холболт хаагдана. API түлхүүр хэрэггүй.

Анхны ханш, лааны түүхийг REST API-аас авна. WebSocket тасарвал дахин холбогдох зуур 30 секунд тутамд REST ашиглана. Холболт сэргэхэд түүхийг дахин авна.

## Түүхэн өгөгдөл ба 20 индикатор

Төслийн үндсэн хавтаснаас PowerShell дээр ажиллуулна. Веб сервер асаах шаардлагагүй.

```powershell
# Шинэ орчинд нэг удаа
.\backend\.venv\Scripts\python.exe -m pip install -r collectors/requirements.txt

# 7 койн × 9 интервал, тус бүр хамгийн сүүлийн 1000 хүртэлх хаагдсан лаа
.\backend\.venv\Scripts\python.exe -m collectors.historical

# Зөвхөн сонгосон хослолуудыг шинэчлэх жишээ
.\backend\.venv\Scripts\python.exe -m collectors.historical --symbols BTCUSDT ETHUSDT --intervals 1m 1h --limit 5000

# Хадгалсан JSON-оос дахин бодох
.\backend\.venv\Scripts\python.exe -m collectors.historical --offline

# Бүх 63 хослолын файлыг шалгах (дор хаяж 34 лаатай үед)
.\backend\.venv\Scripts\python.exe -m collectors.verify
```

Команд ажиллах бүрд сонгосон хослолын файлуудыг шинээр сольдог. Өмнөх урт түүхээ хадгалахын тулд --limit утгаа багасгахгүй байх хэрэгтэй. Бирж дээр үүссэнээс хойших түүх хүрэлцэхгүй бол байгаа бүх хаагдсан лааг авна. Таталтыг эхлүүлэх үеийн Binance серверийн цагаар тасалбар болгоно.

- data/raw/BTCUSDT/1m.json файлд Binance Spot kline мөрүүд бүрэн эхээрээ бий.
- data/processed/BTCUSDT/1m.csv файлд сонгосон 10 талбар байна. open_time, close_time нь UTC Unix миллисекунд. volume болон taker_buy_volume нь үндсэн койноор, quote_asset_volume нь USDT-ээр хэмжигдэнэ.
- data/features/BTCUSDT/1m.csv нь дээрх 10 талбар болон 114 тооцоолсон баганатай. Windows дээр минутын файл 1m, сарын файл 1mo нэртэй. Командад сар сонгохдоо 1M гэж бичнэ.

Тохиргоо analysis/indicators.py дотор бий. SMA(20), EMA(20), RSI(14), MACD(12,26,9), Bollinger(20,2σ), ATR(14), VWAP(20), OBV, ADX(14), Stochastic(14,3) ашиглана. VWAP нь сүүлийн 20 лааны нийт USDT дүнг нийт үндсэн койны хэмжээнд хуваана. OBV тэгээс эхэлнэ. Индикаторууд зөвхөн тухайн болон өмнөх лааг ашиглана. Хүрэлцэхгүй түүх болон тодорхойгүй харьцааг хоосон үлдээнэ.

## Binance Spot бүрэн түүх

PowerShell дээр төслийн үндсэн хавтаснаас ажиллуулна. Эхлээд collectors/requirements.txt суулгасан байна.

```powershell
.\backend\.venv\Scripts\python.exe -m collectors.archive
.\backend\.venv\Scripts\python.exe -m collectors.build_history
.\backend\.venv\Scripts\python.exe -m collectors.check_gaps
.\backend\.venv\Scripts\python.exe -m collectors.build_history
.\backend\.venv\Scripts\python.exe -m collectors.verify_history
```

Эхний команд өмнө татсан сарын ZIP архивыг алгасаж, энэ сарын үлдэгдэл болон өдөр, долоо хоног, сарын түүхийг Binance REST API-аас шинэчилнэ. Хоёр дахь команд хаагдсан лааг нэгтгэж, индикатор тооцно. Гурав дахь команд цагийн завсрыг REST API-тай тулгана. Дөрөв дэх команд нөхсөн лаатай файлуудыг дахин тооцно. Сүүлийн команд 63 хослолын Parquet файлуудын бүтэц, эхлэл, төгсгөлийг шалгана.

- data/raw/archive дотор сарын ZIP архив болон REST хариу хадгалагдана.
- data/processed дотор 10 баганатай, data/features дотор 124 баганатай Parquet файлууд бий. Хуучин CSV нь тусдаа богино түүх.
- data/history.json нь UTC миллисекундээр эхлэл, төгсгөл, таталтын хязгаар, мөрийн тоо, цагийн зөрүү, хассан мөрүүдийг хадгална. gaps хэсгийн start нь өмнөх хаалтын дараах миллисекунд, end нь дараагийн нээлтийн өмнөх миллисекунд. Бирж лааг эрт хаасан тохиолдолд бүтэн лаа дутсан гэсэн үг биш. Утга зохиож нөхөхгүй. Индикатор дараалсан бодит мөрөөр тооцогдоно.

```python
import pandas as pd

df = pd.read_parquet("data/features/BTCUSDT/1m.parquet",
                     columns=["open_time", "close", "rsi_14"])
df["open_time"] = pd.to_datetime(df["open_time"], unit="ms", utc=True)
print(df.tail())
```


## Нэмэлт индикатор ба AI сургалтын үзүүлэлтүүд

data/features доторх CSV болон Parquet файл бүр 124 баганатай. Үүнээс 10 нь эх өгөгдөл, 29 нь 20 индикаторын гаралт, 10 нь сургалтын үзүүлэлт, 25 нь лааны хэлбэр, 20 нь зах зээлийн бүтэц, 30 нь дэмжлэг ба эсэргүүцлийн бүсийн үзүүлэлт. Дараах командыг төслийн үндсэн хавтаснаас ажиллуулахад data/processed файлуудаас тооцооллыг дахин хийж data/features доторх харгалзах файлыг солино.

```powershell
.\backend\.venv\Scripts\python.exe -m collectors.refresh_features
.\backend\.venv\Scripts\python.exe -m unittest analysis.test_indicators
.\backend\.venv\Scripts\python.exe -m collectors.verify
.\backend\.venv\Scripts\python.exe -m collectors.verify_history
```

| Багана | Тооцоолол |
|---|---|
| ema_50, ema_100, ema_200 | Хаалтын үнээр EMA, тухайн цонх дүүрсэн үеэс |
| supertrend, supertrend_direction | Wilder ATR(10) × 3, анхны чиглэл −1, өсөх +1, буурах −1 |
| ichimoku_tenkan, ichimoku_kijun | 9 болон 26 лааны дээд, доод үнийн дундаж |
| ichimoku_span_a, ichimoku_span_b | 26 лааны өмнөх Tenkan, Kijun дундаж болон 52 лааны дээд, доод үнийн дундаж. Ирээдүйн хаалтын үнийг татах Chikou багана оруулаагүй |
| mfi_14, cmf_20, cci_20 | Money Flow Index (0–100), Chaikin Money Flow, Commodity Channel Index (0.015) |
| volume_delta | 2 × taker_buy_volume − volume, үндсэн койноор |
| historical_volatility_20 | Нэг лааны лог өгөөжийн сүүлийн 20 утгын түүврийн стандарт хазайлт, жилд шилжүүлээгүй |
| return_1, return_5 | close / өмнөх 1 эсвэл 5 лааны close − 1. 0.01 нь 1% |
| body_size, upper_wick, lower_wick | Биеийн абсолют хэмжээ ба хоёр сүүдрийн урт, USDT |
| volume_ratio | Тухайн volume / өмнөх 20 лааны дундаж volume |
| buy_pressure, sell_pressure | Taker худалдан авалт ба борлуулалтын нийт хэмжээнд эзлэх хувь, 0–1 |
| distance_ema_200 | 100 × (close / ema_200 − 1), хувиар |
| atr_percent | 100 × atr_14 / close, хувиар |

Үзүүлэлтүүд тухайн лаа хаагдсаны дараа мэдэгдэнэ. Тооцоо нь дараалсан бодит мөрүүд дээр явна. Хугацааны тасалдлыг нөхөхгүй. Түүх хүрэлцэхгүй эсвэл харьцааны хуваарь тэг байвал хоосон утга үлдэнэ. Сарын түүхийн бүх мөрөнд EMA 200 байхгүй тул сургалтын баганаа сонгосны дараа шаардлагатай багануудаар л хоосон утга шүүнэ.



## Лааны 25 хэлбэр

[Дүрэм ба жишээ](analysis/candlestick.md) · [Статистик](reports/pattern_statistics.csv) · [Цагийн шалгалт](reports/timestamp_audit.csv) · [Зөрүүний жагсаалт](reports/timestamp_discrepancies.csv)

50–74 дэх баганад 1 нь илэрсэн, 0 нь шалгасан ч илрээгүй, NA нь түүх хүрэлцээгүй эсвэл хүчингүй цонхыг тэмдэглэнэ. Parquet файлд nullable Int8, CSV файлд 0, 1 эсвэл хоосон утга хадгална. Нэг лаа хэд хэдэн дүрэмд таарч болно. Тайлангийн хувь зөвхөн шалгах боломжтой цонхуудаас тооцогдоно.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest analysis.test_candlestick analysis.test_indicators
.\backend\.venv\Scripts\python.exe -m collectors.pattern_features --pilot
.\backend\.venv\Scripts\python.exe -m collectors.pattern_features
.\backend\.venv\Scripts\python.exe -m collectors.verify_patterns
```

Командууд хадгалсан өгөгдөл дээр ажиллана. --pilot нь BTCUSDT 15m-ийг түр файлд шалгана. Бүрэн ажиллуулахад 63 хослолын CSV, Parquet файлуудыг шалгасны дараа файл тус бүрийг атомоор солино. Шинэ хаагдсан лаанд analysis.candlestick.PatternStream.update ашиглана.


## Зах зээлийн бүтэц

[Тооцооллын дүрэм](analysis/market_structure.md) · [63 хослолын статистик](reports/market_structure_statistics.csv) · [Баталгаажсан үйл явдлууд](reports/market_structure_events.parquet)

75–94 дэх багана нь зах зээлийн бүтэц. Анхны тохиргоогоор оргил, ёроолыг баруун талын гурван лаа хаагдсаны дараа тэмдэглэнэ. Арилжааны биелэлт эсвэл дохиог үнэлэхдээ зөвхөн баталгаажсан цагаас нь хэрэглэнэ. Цаг тасарсан үед ATR, тренд болон түвшнүүдийг шинээр эхлүүлнэ.

Төслийн үндсэн хавтаснаас сүлжээгүй ажиллуулна. Эхний туршилт үндсэн өгөгдлийг солихгүй. Бүрэн шинэчлэлт нь 74 эх баганыг хадгалан бүтцийн 20 баганыг дахин тооцож тайланг шинэчилнэ.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest analysis.test_indicators analysis.test_candlestick analysis.test_market_structure
.\backend\.venv\Scripts\python.exe -m collectors.structure_features --pilot
.\backend\.venv\Scripts\python.exe -m collectors.structure_features
.\backend\.venv\Scripts\python.exe -m collectors.verify_structure
```

```python
import pandas as pd

events = pd.read_parquet("reports/market_structure_events.parquet",
    filters=[("symbol", "=", "BTCUSDT"), ("timeframe", "=", "15m")])
for key in ["pivot_open_ms", "confirmation_open_ms", "confirmation_close_ms"]:
    events[key] = pd.to_datetime(events[key], unit="ms", utc=True)
print(events.tail())
```


## Дэмжлэг ба эсэргүүцлийн бүс

[Дүрэм ба тохиргоо](analysis/support_resistance.md) · [Статистик](reports/sr_statistics.csv) · [Өгөгдлийн чанар](reports/sr_data_quality.csv) · [Үйл явдлын бүртгэл](reports/sr_events.parquet)

95–124 дэх багана нь баталгаажсан оргил, ёроол дээр үндэслэнэ. Өмнөх лааны хилээр эвдрэл шалгаад, одоогийн лааны хаалтад мэдэгдсэн шинэ түвшнийг дараа нь оруулна. Хүчний оноо нь магадлал илэрхийлэхгүй. Одоогийн өгөгдөл Binance Spot зах зээлийнх.

```powershell
.\backend\.venv\Scripts\python.exe -m unittest discover -s analysis
.\backend\.venv\Scripts\python.exe -m collectors.sr_features --pilot
.\backend\.venv\Scripts\python.exe -m collectors.resume_sr
.\backend\.venv\Scripts\python.exe -m collectors.verify_sr
```

Таталт хийхгүй. Тасарвал resume_sr командыг дахин ажиллуулна. Туршилтын тохиргоог collectors/sr_features.py доторх CONFIGS-д timeframe тус бүрээр өгнө. Түүхийг өөрчилсөн бол тайлан шинэчлэхийн тулд resume_sr-ийг ажиллуулна. Хуучин 94 баганатай файлыг мөн шууд боловсруулна.

```python
import pandas as pd

levels = pd.read_parquet("data/features/BNBUSDT/1d.parquet",
    columns=["open_time", "close", "support_1", "resistance_1", "support_strength_1"])
audit = pd.read_parquet("reports/sr_events.parquet",
    filters=[("symbol", "=", "BNBUSDT"), ("timeframe", "=", "1d")])
```

## Multi-timeframe research

See [15m alignment, formulas, generation and verification](analysis/multi_timeframe.md) for the separate 196-column Spot outputs and quality reports.

## Chart patterns

See [geometry, lifecycle, build and verification](analysis/chart_patterns.md) and the [offline historical examples](reports/chart_pattern_examples.html). The separate 226-column research datasets preserve all 196 MTF fields.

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
 
## Live Spot paper V1

[PowerShell командууд, баталгаажуулалт, API, өртөг ба хязгаарлалт](paperlab/README.md). D:\CryptoML дотроос `.\backend\.venv\Scripts\python.exe -B -m paperlab.service --stage paper --api` ажиллуулна. Нөгөө терминалд `.\backend\.venv\Scripts\python.exe -B -m paperlab.monitor status` ашиглана. Одоогийн загварууд SHADOW_ONLY. Шаардлагатай түүх дутуу үед WARMING_UP хэвээр байна. Нэг ч бодит захиалга илгээх боломжгүй.

## Live readiness audit
[Audit and manual rollout](reports/live_readiness_audit/FINDINGS.md) — M0/M3 SHADOW_ONLY. Keep the 503-bar floor. System Health reports E1 and E3 independently after manual rollout.
