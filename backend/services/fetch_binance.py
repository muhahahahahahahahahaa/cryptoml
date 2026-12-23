import httpx
from fastapi import HTTPException


async def fetch_binance(endpoint: str, params: dict) -> list:
    async with httpx.AsyncClient(timeout=7) as client:
        for host in ("data-api.binance.vision", "api.binance.com"):
            try:
                response = await client.get(
                    f"https://{host}/api/v3/{endpoint}", params=params
                )
                if response.status_code in (418, 429):
                    raise HTTPException(429, "Binance rate limit reached")
                response.raise_for_status()
                rows = response.json()
                if isinstance(rows, list) and rows:
                    return rows
            except (httpx.HTTPError, ValueError):
                continue
    raise HTTPException(502, "Binance unavailable")
