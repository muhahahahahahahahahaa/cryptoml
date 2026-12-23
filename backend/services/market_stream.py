import asyncio
import json
import logging

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from market_config import SYMBOLS, CANDLE_LIMITS
from services.merge_event import merge_event

channels = ["trade", "ticker", *("kline_" + interval for interval in CANDLE_LIMITS)]
streams = "/".join(f"{symbol.lower()}usdt@{channel}" for symbol in SYMBOLS for channel in channels)


async def market_stream(state: dict):
    failures = 0
    while True:
        port = (9443, 443)[failures % 2]
        url = f"wss://stream.binance.com:{port}/stream?streams={streams}"
        try:
            async with connect(url, open_timeout=8, close_timeout=2) as socket:
                while True:
                    message = await asyncio.wait_for(socket.recv(), timeout=12)
                    merge_event(state, json.loads(message)["data"])
                    failures = 0
        except (OSError, WebSocketException, ValueError, KeyError) as exc:
            logging.warning("Binance stream disconnected: %s", exc)
            state.clear()
            failures += 1
            await asyncio.sleep(min(30, 2 ** min(failures, 5)))
