from fastapi import FastAPI

from routes.get_candles import get_candles
from routes.get_quotes import get_quotes
from routes.live_market import live_market

app = FastAPI(title="CryptoML")
app.get("/api/quotes")(get_quotes)
app.get("/api/candles")(get_candles)
app.websocket("/api/live")(live_market)

from routes.paper_v1 import router as paper_router
app.include_router(paper_router)
