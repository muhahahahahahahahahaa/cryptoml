"""Run from the project root with python -m collectors.historical."""
import argparse
import asyncio
import json
from pathlib import Path

import httpx

from backend.market_config import CANDLE_LIMITS, SYMBOLS

DATA = Path(__file__).resolve().parents[1] / "data"
PAIRS = [s + "USDT" for s in SYMBOLS]


async def get_json(client, endpoint, **params):
    for attempt in range(4):
        host = ("data-api.binance.vision", "api.binance.com")[attempt % 2]
        try:
            response = await client.get(f"https://{host}/api/v3/{endpoint}", params=params)
            if response.status_code in (418, 429):
                raise RuntimeError("Binance rate limit. Retry after " +
                                   response.headers.get("Retry-After", "60") + " seconds")
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            if attempt == 3:
                raise
            await asyncio.sleep(2 ** attempt)


async def download(client, pair, interval, count, cutoff):
    rows = []
    end = cutoff - 1
    while len(rows) < count:
        limit = min(1000, count - len(rows) + 1)
        page = await get_json(client, "klines", symbol=pair, interval=interval,
                              endTime=end, limit=limit)
        if not page:
            break
        if page[-1][0] > end:
            raise ValueError("Invalid page boundary")
        rows = [r for r in page if r[6] < cutoff] + rows
        end = page[0][0] - 1
        if len(page) < limit:
            break
    if not rows:
        raise ValueError("No closed candles")
    return rows[-count:]


async def run(args):
    from collectors.prepare import prepare
    async with httpx.AsyncClient(timeout=20) as client:
        cutoff = None if args.offline else (await get_json(client, "time"))["serverTime"]
        semaphore = asyncio.Semaphore(4)
        failures = []

        async def collect(pair, interval):
            # Windows treats 1m and 1M as the same filename.
            stem = Path(pair) / ("1mo" if interval == "1M" else interval)
            path = (DATA / "raw" / stem).with_suffix(".json")
            async with semaphore:
                try:
                    if args.offline:
                        rows = json.loads(path.read_text(encoding="utf8"))
                    else:
                        rows = await download(client, pair, interval, args.limit, cutoff)
                    await asyncio.to_thread(prepare, DATA, stem, rows, not args.offline)
                    print(pair, interval, len(rows), flush=True)
                except (OSError, ValueError, httpx.HTTPError) as exc:
                    failures.append((pair, interval, str(exc)))
                    print("FAILED", pair, interval, exc, flush=True)

        await asyncio.gather(*(collect(p, i) for p in args.symbols for i in args.intervals))
        if failures:
            raise SystemExit(f"{len(failures)} failed: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", choices=PAIRS, default=PAIRS)
    parser.add_argument("--intervals", nargs="+", choices=list(CANDLE_LIMITS), default=list(CANDLE_LIMITS))
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    asyncio.run(run(args))
