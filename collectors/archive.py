"""Cache original Binance Spot monthly files and REST tails."""
import asyncio
import io
import json
import zipfile
from datetime import datetime, timezone

import httpx

from collectors.historical import DATA, PAIRS, CANDLE_LIMITS, get_json

CACHE = DATA / "raw" / "archive"


def months(start, end):
    year, month = start.year, start.month
    while (year, month) < (end.year, end.month):
        yield f"{year:04}-{month:02}"
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


async def archive(client, folder, pair, interval, month):
    name = f"{pair}-{interval}-{month}.zip"
    path = folder / name
    if path.exists():
        return
    url = f"https://data.binance.vision/data/spot/monthly/klines/{pair}/{interval}/{name}"
    for attempt in range(4):
        try:
            res = await client.get(url)
            res.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(res.content)) as z:
                if len(z.namelist()) != 1 or z.testzip():
                    raise zipfile.BadZipFile(name)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(res.content)
            tmp.replace(path)
            return
        except (httpx.HTTPError, zipfile.BadZipFile):
            if attempt == 3:
                raise
            await asyncio.sleep(2 ** attempt)


async def sync():
    CACHE.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=45, follow_redirects=True) as client:
        cutoff = (await get_json(client, "time"))["serverTime"]
        end = datetime.fromtimestamp(cutoff / 1000, timezone.utc)
        boundary = int(end.replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()*1000)
        starts = {}
        for pair in PAIRS:
            first = await get_json(client, "klines", symbol=pair, interval="1m", startTime=0, limit=1)
            starts[pair] = datetime.fromtimestamp(first[0][0]/1000, timezone.utc)
        print("First minutes", starts, flush=True)
        gates = asyncio.Semaphore(10)
        failed = []

        async def fetch(pair, interval, month):
            folder = CACHE / pair / interval
            folder.mkdir(parents=True, exist_ok=True)
            async with gates:
                try:
                    await archive(client, folder, pair, interval, month)
                except Exception as exc:
                    failed.append((pair, interval, month))
                    print("Failed", pair, interval, month, exc, flush=True)

        async def tails(pair):
            for interval in reversed(CANDLE_LIMITS):
                folder = CACHE / pair / ("1mo" if interval == "1M" else interval)
                folder.mkdir(parents=True, exist_ok=True)
                cursor = 0 if interval in ("1d", "1w", "1M") else boundary
                rows = []
                while cursor < cutoff:
                    page = await get_json(client, "klines", symbol=pair, interval=interval,
                                          startTime=cursor, endTime=cutoff-1, limit=1000)
                    if not page:
                        break
                    if page[0][0] < cursor:
                        raise ValueError("Invalid cursor")
                    rows.extend(r for r in page if r[6] < cutoff)
                    cursor = page[-1][6] + 1
                    if len(page) < 1000:
                        break
                    await asyncio.sleep(.4)
                tmp = folder / "tail.tmp"
                tmp.write_text(json.dumps(dict(cutoff=cutoff, rows=rows)), encoding="utf8")
                tmp.replace(folder / "tail.json")
            print("REST", pair, flush=True)

        tasks = [asyncio.create_task(tails(pair)) for pair in PAIRS]
        for interval in list(CANDLE_LIMITS)[:6]:
            await asyncio.gather(*(fetch(p, interval, m) for p in PAIRS for m in months(starts[p], end)))
            print("Archives", interval, len(failed), "failures", flush=True)
        await asyncio.gather(*tasks)
        if failed:
            raise SystemExit(str(failed))


if __name__ == "__main__":
    asyncio.run(sync())
