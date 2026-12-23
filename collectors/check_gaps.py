"""Look up missing time spans in Binance Spot REST, caching responses."""
import asyncio
import json
import time
import httpx

from collectors.historical import DATA, PAIRS, CANDLE_LIMITS, get_json
from collectors.archive import CACHE


async def check(client, item):
    pair, interval = item["pair"], item["interval"]
    folder = CACHE / pair / ("1mo" if interval == "1M" else interval)
    path = folder / "gaps.json"
    if path.exists() and path.stat().st_mtime > (folder / "tail.json").stat().st_mtime:
        return
    extra = []
    for gap in item["gaps"]:
        start, end = gap["start"], gap["end"]
        while start <= end:
            rows = await get_json(client, "klines", symbol=pair, interval=interval,
                                  startTime=start, endTime=end, limit=1000)
            for row in rows:
                if start <= row[0] <= row[6] <= end:
                    extra.append(row)
            if len(rows) < 1000:
                break
            start = rows[-1][0] + 1
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(extra))
    tmp.replace(path)
    if extra:
        print("Recovered", pair, interval, len(extra), flush=True)


async def run():
    done = set()
    deadline = time.monotonic() + 5400
    async with httpx.AsyncClient(timeout=20) as client:
        while len(done) < len(PAIRS)*len(CANDLE_LIMITS):
            items = json.loads((DATA / "history.json").read_text())
            for key, item in items.items():
                if key not in done:
                    if item["gaps"]:
                        await check(client, item)
                    done.add(key)
            if time.monotonic() > deadline:
                raise TimeoutError("Incomplete build")
            if len(done) < len(PAIRS)*len(CANDLE_LIMITS):
                await asyncio.sleep(20)
    print("Checked", len(done))


if __name__ == "__main__":
    asyncio.run(run())
