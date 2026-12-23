import json

from market_config import SYMBOLS
from services.fetch_binance import fetch_binance


async def get_quotes():
    pairs = [symbol + "USDT" for symbol in SYMBOLS]
    rows = await fetch_binance("ticker/24hr", {"symbols": json.dumps(pairs, separators=(",", ":"))})
    fields = ("symbol", "lastPrice", "priceChangePercent", "highPrice", "lowPrice", "quoteVolume")
    return {row["symbol"]: {key: row[key] for key in fields} for row in rows}
