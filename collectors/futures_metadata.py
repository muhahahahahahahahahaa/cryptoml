from collectors.futures_config import PAIRS,ROOT,now,save,API


def resolve(exchange,spot):
    if spot not in PAIRS:
        raise ValueError("Unknown canonical symbol")
    base = spot[:-4]
    multiplier = 1000 if base=="SHIB" else 1
    expected = "1000SHIB" if multiplier==1000 else base
    candidates = [s for s in exchange["symbols"] if s["baseAsset"]==expected
        and s["quoteAsset"]==s["marginAsset"]=="USDT" and s["contractType"]=="PERPETUAL"
        and s["symbol"]==s["pair"]==expected+"USDT"]
    if len(candidates)!=1:
        raise ValueError("Missing or ambiguous perpetual "+spot)
    s = candidates[0]
    filters = {f["filterType"]:f for f in s["filters"]}
    return dict(spot_symbol=spot,futures_symbol=s["symbol"],base_asset=s["baseAsset"],
        quote_asset=s["quoteAsset"],margin_asset=s["marginAsset"],contract_type=s["contractType"],
        contract_multiplier=multiplier,onboard_date=int(s["onboardDate"]),trading_status=s["status"],
        tick_size=filters["PRICE_FILTER"]["tickSize"],step_size=filters["LOT_SIZE"]["stepSize"],
        minimum_quantity=filters["LOT_SIZE"]["minQty"],minimum_notional=filters["MIN_NOTIONAL"]["notional"])


def snapshot(client):
    exchange = client.api("/fapi/v1/exchangeInfo")
    stamp = now()
    save(ROOT/"metadata"/f"exchangeInfo-{stamp}.json",exchange)
    for rate in exchange["rateLimits"]:
        if rate["rateLimitType"]=="REQUEST_WEIGHT" and rate["interval"]=="MINUTE":
            client.weight = int(rate["limit"])
    mappings = [dict(resolve(exchange,s),retrieved_at=stamp,market="usdm",source_url=API+"/fapi/v1/exchangeInfo")
                for s in PAIRS]
    save(ROOT/"metadata"/"contracts.json",mappings)
    info = client.api("/fapi/v1/fundingInfo")
    save(ROOT/"metadata"/f"fundingInfo-{now()}.json",info)
    return mappings,min(now(),int(client.api("/fapi/v1/time")["serverTime"]))

