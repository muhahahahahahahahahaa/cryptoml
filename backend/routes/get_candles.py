from fastapi import HTTPException

from market_config import CANDLE_LIMITS, SYMBOLS
from services.fetch_binance import fetch_binance
from services.parse_candle import parse_candle


async def get_candles(symbol: str, interval: str):
    if symbol not in SYMBOLS or interval not in CANDLE_LIMITS:
        raise HTTPException(422, "Unsupported symbol or interval")

    rows = await fetch_binance("klines", {
        "symbol": symbol + "USDT",
        "interval": interval,
        "limit": CANDLE_LIMITS[interval],
    })
    return [parse_candle(row) for row in rows]
