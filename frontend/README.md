# CryptoML · Spot research terminal

Next.js 16 / React 19. Зөвхөн дотоод сүлжээний өөрийн компьютер дээрх туршилтын интерфэйс. Нэвтрэх эрх, биржийн түлхүүр, хөрөнгө шилжүүлэх болон захиалга илгээх үйлдэл байхгүй. Дансны сонголт, графикийн зураглал, харагдац зөвхөн браузерын localStorage-д хадгалагдана.

## PowerShell

Node 26.15.0, Chrome, төслийн backend виртуал орчин дээр шалгав. Локал SQLite архивт Node-ийн node:sqlite шаардлагатай. Төслийн үндсэн байрлал D:\CryptoML хэвээр байна.

```powershell
Set-Location D:\CryptoML\frontend
npm.cmd ci
# Сонголтоор анх удаа, өмнөх .env.local файлыг дарж бичихгүй
if (-not (Test-Path .env.local)) { Copy-Item .env.local.example .env.local }
```

Хөгжүүлэлтийн горим болон production build-ийг нэг хавтсанд зэрэг ажиллуулахгүй. Одоо ажиллаж буй FastAPI-г ашиглана.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/live/status
```

Хариу ирвэл давхар сервис бүү асаа. Backend болон PaperLab бичигч хоёулаа зогссон үед тусдаа цонхонд дараах командыг ажиллуулна. Зөвхөн API зогссон, бичигч ажиллаж байгаа бол backend хавтсаас .\.venv\Scripts\python.exe -B -m uvicorn main:app --host 127.0.0.1 --port 8000 ашиглаж болно.

```powershell
Set-Location D:\CryptoML
.\backend\.venv\Scripts\python.exe -B -m paperlab.service --stage paper --api
```

Хөгжүүлэлт

```powershell
Set-Location D:\CryptoML\frontend
npm.cmd run dev -- --hostname 127.0.0.1
```

Production горим

```powershell
Set-Location D:\CryptoML\frontend
npm.cmd run build
npm.cmd run start -- --hostname 127.0.0.1 --port 3105
```

Тусдаа PowerShell цонхонд production хаягийг нээх ба шалгах

```powershell
Set-Location D:\CryptoML\frontend
Start-Process http://127.0.0.1:3105
.\node_modules\.bin\tsc.cmd --noEmit
npm.cmd run lint
node --test tests/core.mjs
$env:TEST_URL='http://127.0.0.1:3105'
node --test tests/archive.mjs
node tests/browser.mjs
node tests/terminal.mjs
```

Хөгжүүлэлтийн хаяг http://127.0.0.1:3000. Playwright тест нь суусан Google Chrome, холбогдсон PaperLab, зах зээлийн бодит архив, одоогийн арилжаагүй төлөвт зориулагдсан. Тусдаа браузерын орчинд сүлжээг түр тасалж шалгана. Бичигч дээр үйлдэл хийхгүй. Зургууд screenshots хавтсанд хадгалагдана. Frontend-ийг зогсоохдоо ажиллуулсан терминалдаа Ctrl+C дарна.

## Өгөгдөл

- NEXT_PUBLIC_API_URL нь Next rewrite-аар /api хүсэлтийг FastAPI руу дамжуулна. NEXT_PUBLIC_WS_URL нь /api/paper/ws холболтын бүрэн хаяг. Өөрчилсний дараа build-ээ шинэчилнэ.
- src/lib/store.ts нь нэг WebSocket, давхардал болон цагийн дарааллын шалгалт, дахин холболт, REST сэргээх ажиллагааг хариуцна. src/lib/core.ts нь өгөгдлийн төрөл, формат болон хэлний толь.
- /archive нь Next сервер талаас зөвхөн data/live/paper.sqlite-г readOnly горимоор нээнэ. Койн, хугацааг жагсаалтаар, доод заагийг 2026-12-01 UTC-аар хязгаарлана. ?s=BTCUSDT&f=15m, before нь UTC миллисекунд. Нэг удаад 401 хүртэл бар, 90,000 хүртэл эх минут, клиентэд 2,400 бар. Бүрэн бус түүхэн цонхыг алгасна. Forming нь одоогийн хаагдсан минутууд болон ажиглагдсан ханшаар шинэчлэгдэнэ. 1m горимд FastAPI /api/candles-ээс зөвхөн сүүлийн лааг авна. Тухайн минутын volume байхгүй үед — гарна.
- ?kind=stats нь 1440 дараалсан хаалттай минутын өөрчлөлт, хэмжээ, дээд, доод ханш, tick size. Хосын худалдааны дэлгэц дээр болон жагсаалтад live last үнэ өөр цагийнх байж болно.
- ?kind=ledger нь хамгийн сүүлийн 5000 fill, бүх дансны 9000 equity бичлэг, 2196 хүртэл өдрийн хаалт, таамаглалын тоо болон зөвшөөрөгдсөн reports/exit_research_v2/full/combined_policy_leaderboard.csv-ийн 1x / 1 минутын мөрүүдийг уншина. Forward ба Historical simulation тусдаа байна. Локал архив observed горимынх. Өөр горимын дансанд observed арилжааг холихгүй.
- Категорийн түүхэн үзүүлэлтүүд 15m forward features SQLite-д хадгалагдсан хугацаагаар хязгаарлагдана. Structure ба pattern тэмдэглэгээг баталгаажсан агшинд байрлуулна. Индикаторын шугамууд харагдах түүхээс браузерт тооцсон графикийн утга. Backend-ийн 266 feature, AI-ийн оролт, прогноз, арилжаа үүнээс үл хамаарна. Графикийн хяналтын мөр болон хүснэгтийг жижиг дэлгэц дээр хөндлөн гүйлгэнэ. Түүхийн эхлэл, дутуу лаа болон дугуйлалтаас тоон ялгаа гарч болно.
- Зураглалд нэг цэгээр хэвтээ шугам, хоёр цэгээр чиглэл, тэгш өнцөгт, Fibonacci болон хэмжилт, гурван цэгээр entry → stop → target зурна. Delete дараад шугамаа сонгоно. CLR нь тухайн хос ба хугацааны зураглалыг арилгана.
- Бүх магадлал 1.5 ATR SL / 2R TP / 4h baseline нөхцөлтэй. WARMING_UP, STALE, DISCONNECTED, SHADOW_ONLY төлөвийг анхаарна. Эрсдэлийн харьцааг жилээр өсгөхгүй. 30 бүтэн өдрийн өгөөж хүрэхгүй бол Sharpe болон Sortino гарахгүй. Бүрэн бус сарын өгөөжийг partial гэж тэмдэглэнэ.
- Тохиргоонд English / Монгол сонголттой. Техникийн нэршил, зарим тайлбар болон backend төлөв англиар үлдэнэ. Дуу болон мэдэгдэл нь браузерын зөвшөөрлөөс хамаарна.
- Lightweight Charts™ by TradingView, Inc. Apache-2.0. [TradingView](https://www.tradingview.com/) · [Lightweight Charts](https://github.com/tradingview/lightweight-charts).
