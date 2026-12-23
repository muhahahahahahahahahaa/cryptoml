# Spot paper V1 ажиллуулах заавар

Зөвхөн нийтийн Binance Spot ханшаар ажиллана. Бодит данс, API түлхүүр, захиалга болон Futures холбогдохгүй. Бүх цаг UTC миллисекунд. PowerShell дээр D дискний төслийн үндсэн хавтсаас ажиллуулна. Одоогийн backend виртуал орчинд судалгааны сангууд болон psutil суусан байх шаардлагатай.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
# Дараах таван командаас нэгийг сонгоно. Нэг горимд нэг бичигч ажиллана.
& $py -B -m paperlab.service --stage collect
& $py -B -m paperlab.service --stage features
& $py -B -m paperlab.service --stage infer
& $py -B -m paperlab.service --stage paper
& $py -B -m paperlab.service --stage paper --api
```

Шат бүр өмнөх ажлаа багтаана. infer шатанд виртуал гүйлгээ хийхгүй. Нээлттэй эсвэл хүлээгдэж буй байрлалтай бол paper шатанд үргэлжлүүлнэ. --api нь өмнөх FastAPI програмыг 127.0.0.1:8000 дээр ажиллуулна. Порт завгүй бол --port 8010 нэмнэ. Uvicorn reload шаардлагагүй. Тусдаа backend асаахад бичигч үүсэхгүй. --seconds 60 нь WebSocket нээгдсэнээс хойших богино шалгалтад зориулагдсан.

Өөр PowerShell цонхонд дараах командуудыг ашиглана.

```powershell
Set-Location D:\CryptoML
$py = '.\backend\.venv\Scripts\python.exe'
& $py -B -m paperlab.monitor status
& $py -B -m paperlab.monitor accounts
& $py -B -m paperlab.monitor recommendations
& $py -B -m paperlab.monitor positions
& $py -B -m paperlab.monitor missed
& $py -B -m paperlab.monitor performance
& $py -B -m paperlab.monitor verify
& $py -B -m paperlab.monitor stop
# Эхний цонхонд процесс хаагдсаны дараа өмнөх төлвөөс үргэлжлүүлнэ
& $py -B -m paperlab.service --stage paper --api
```

--mode baseline нэмбэл тусдаа data/live/baseline сан, 6 шинэ виртуал данс ашиглана. Энэ горимын monitor команд бүрд --baseline нэмнэ. Нэг портыг хоёр процесст зэрэг оноож болохгүй.

## Баталгаажуулалт

```powershell
& $py -B -m unittest discover -s analysis
& $py -B -m unittest discover -s tests
& $py -B -m paperlab.monitor verify
```

verify нь SQLite бүрэн бүтэн байдал, хугацааны тасалдал, дансны үлдэгдэл, загвар болон replay баримтын хэшийг шалгана. Доорх хоёр команд зөвхөн хөгжүүлэлтийн түүхээр data/live/checkpoints дахь баримтыг дахин үүсгэнэ. Ажиллаж буй үйлчилгээг эхлээд зогсооно.

```powershell
& $py -B -m paperlab.features
& $py -B -m paperlab.models
```

Эхнийх нь BTC-ийн 60,000 минутын нэг багц болон 3,929 минутын хэсгүүдийн 4,000 мөрийг харьцуулна. Баганын нэр, дараалал, dtype, null, цаг болон утгыг rtol=1e-9, atol=1e-11 хүлцлээр шалгана. Хоёр дахь нь хадгалсан CatBoost-ыг уншиж өмнөх OOF-оос logistic калибровкыг сэргээнэ. Анхны магадлалын atol=1e-7, калибровк, EV, босгын atol=1e-6. Загвар бүрд 7 койноос 616 жишээ. Баримтын хэш зөрвөл inference зогсоно. Шалтгааныг шалгалгүйгээр service.validated дэх хэшийг бүү шинэчил.

## Өгөгдөл ба бэлэн байдал

2026-12-01 00:00 UTC-ээс эхэлсэн 1m түүхийг зөвхөн халаалт, тасалдал нөхөхөд ашиглана. Анхны асаалтаас хойших алгассан 15m шийдвэрийг missed-д хадгална. Нөхсөн лаагаар шинэ арилжаа нээхгүй. REST лаанд exchange event time, bookTicker-д E байхгүй бол null. WebSocket цагийг локал хүлээн авсан цаг болон хэмжсэн зөрүүгээр тэмдэглэнэ. Биржийн цагтай зөрүү 120 секунд давбал зогсоно. Унтах эсвэл холболт тасрахад шинэ цаг, дүрэм, дутуу минутыг шалгана.

SQLite WAL нь данс, хүлээгдэж буй үйлдэл, хаалттай лаа болон аудитын эх сурвалж. Бүрэн цагийн өгөгдлийг UTC өдрөөр хувааж ZSTD Parquet-д атомоор солино. --sample 5 нь quote хадгалах секундийн зай. --retention 120 нь зах зээлийн архивын хоногийн доод тохиргоо. Quotes, features, quality бичлэг SQLite-д 3 хоног, арилжааны журнал, оноо, equity болон дохио урт хугацаанд үлдэнэ. 1 GiB сул зайн хамгаалалттай. Бүтэн order book болон aggTrade хадгалахгүй. Удаан ажиллуулах үед журналын хэмжээг хянана.

GET /api/live/features/BTCUSDT дахь lookback нь 266 баганын timeframe, цонх, боломжит барын тоо, сонгосон загварыг өгнө. Зарим баганад тогтмол яг нэг хангалттай урт байхгүй. EMA, Wilder, хуримтлал эхлэлийн утгаас, swing ба бүсүүд бодит үйл явдлаас хамаарна. window нь ийм тохиолдолд хамгаалалтын босго. 3+3 swing, ATR14, 2 хүрэлт, 5 барын зай, 500 барын бүсийн хугацаа, 10–200 барын chart болон 64 pivot, 1440 минутын volume profile ашиглана. 15m, 30m, 1h, 4h тус бүрд 503 бүтэн бар шаардах консерватив сонголт хийсэн. 4h EMA200 дангаараа 48,000 минут. Хамгийн урт босго 120,720 минут. Хугацаа дүүрсэн ч үйл явдал тохиолдоогүй талбар null хэвээр байна. Дахин эхлэхэд сүүлийн 120 хоног дотроос төлөвийг сэргээнэ. Үүнээс урт хуримтлагдсан утга тасралтгүй ажилласан хувилбараас зөрж болно.

M0 expanding 184, M3 rolling 36 сар 187 оролттой. 2025-06 fold, 2025-05-31 23:59:59.999 UTC сургалтын төгсгөл. Хоёулаа SHADOW_ONLY. Хувиргалт ml.feature_registry.transform, төрөлх NaN, ангиллын дараалал TP_FIRST, SL_FIRST, TIMEOUT. Магадлал болон EV нь дандаа 1.5 ATR SL, 2R TP, 240 минутын анхны нөхцөлд хамаарна. E1 нь M0 калибровкын өмнөх босго 0.03291297413950141 R. E3 нь M3-ийн өмнөх 30 UTC хоногийн 7 койны нийлсэн дор хаяж 500 хүчинтэй онооны 99.5 перцентиль. Одоогийн өдрийн оноо орохгүй. Ижил шийдвэрийн багц 20 секундэд багтаж ирээгүй бол алгасна.

## Виртуал гүйцэтгэл

Данс 1–6 дарааллаар E1/P15, E3/P10, E3/P15, E3/P06, E1/P00, E3/P00. Тус бүр 1000 USDT. P00 1.5 ATR/2R/240 минут, P06 1.5/3R/360, P10 2/2R/360, P15 2/3R/360 ба 12 bps тооцоолсон зардал дээд тал нь 0.15R. Нэг байрлалд 0.5%, нийт 2%, нэг койнд 45%, хамааралтай бүлэгт 65%, нийт өртөг 100%, 3 байрлал, өдрийн алдагдал 2%, 10% уналтад эрсдэлийг хагаслана. 96 өгөөжийн абсолют корреляц 0.7, cooldown 15 минут. Нэг минутын эргэлтийн 1%, сөрөг хөдөлгөөний нөөц 10 bps.

Шийдвэрээс 60 секунд хүлээнэ. Дараагийн 5 секундэд шаардлага хангахгүй бол хүчингүй. Observed нь ask авах, bid зарах, нэг талдаа 4 bps шимтгэл, 1 bps гулсалт. Spread аль хэдийн үнэд орсон. Best quantity хэмжээгээр хязгаарлана. Хэсэгчилсэн оролтын үлдэгдлийг авахгүй. Baseline нь шинэ минутын нээлт, нэг талдаа 6 bps, SL ба TP нэг лаанд хүрвэл SL түрүүлнэ. Бодит урсгалд update ирэх дарааллаар гүйцэтгэх тул түүхэн портфелийн эрэмбэтэй ялгаатай байж болно. Тасарсан bid замыг OHLC-оор таахгүй. Unresolved үлдвэл тухайн дансанд дахин орохыг хориглоно. Baseline зөвхөн бүрэн минутын нотолгоогоор сэргээнэ.

## Frontend холболт

/api/live/status, /api/live/markets, /api/live/features/{symbol}, /api/ai/models, /api/ai/predictions, /api/ai/recommendations, /api/ai/recommendations/{symbol}, /api/paper/accounts, /api/paper/accounts/{account_id}, /api/paper/positions, /api/paper/trades, /api/paper/equity, /api/paper/performance, /api/paper/rejections, /api/paper/health, /api/paper/missed нь зөвхөн GET. Хариуны талбарууд api_version=1, paper_only=true, mode, state, as_of, data. Түүхийн жагсаалт сүүлийн 100 бичлэг. performance нь хүсэлт ирэхэд UTC өдөр, долоо хоног, сар, данс болон койноор автоматаар нэгтгэнэ. Хэсэгчилсэн хаалт тусдаа тоологдоно. Ашиг алдагдлын харьцаа тодорхойгүй бол null.

ws://127.0.0.1:8000/api/paper/ws секунд бүр health, markets, candles, predictions, recommendations, positions, accounts өгнө. Одоогийн /api/live хэвээр. Next.js талаас ижил origin proxy ашиглаж болно. Snapshot нь хамгийн сүүлд хадгалагдсан утга. state, connected, feature_quality, decision_timestamp, entry_valid_until шалгаж хуучин LONG-ийг идэвхтэй мэт үзүүлэхгүй. Эхний WARMING_UP жагсаалт нь төлөвийн мэдээлэл. UI болон бодит арилжаа энэ хувилбарт орохгүй.
