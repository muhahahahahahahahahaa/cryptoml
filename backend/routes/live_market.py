import asyncio

from fastapi import WebSocket, WebSocketDisconnect

from market_config import SYMBOLS, CANDLE_LIMITS
from services.market_stream import market_stream

state = {}
subscribers = set()
producer = None


async def live_market(websocket: WebSocket, symbol: str, interval: str):
    global producer
    if symbol not in SYMBOLS or interval not in CANDLE_LIMITS:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    if not subscribers:
        producer = asyncio.create_task(market_stream(state))
    subscribers.add(websocket)
    key = symbol + "USDT/" + interval
    try:
        # Allow the upstream handshake before reporting a disconnection.
        for _ in range(80):
            if state.get("updated"):
                break
            await asyncio.sleep(0.1)
        while True:
            quotes = {s: q for s, q in state.get("quotes", {}).items() if "quoteVolume" in q}
            recent = state.get("candles", {}).get(key, {})
            await websocket.send_json({
                "quotes": quotes,
                "candles": list(recent.values()),
                "updated": state.get("updated"),
            })
            await asyncio.sleep(0.25 if quotes else 1)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        subscribers.discard(websocket)
        if not subscribers:
            producer.cancel()
            state.clear()
