def merge_event(state: dict, event: dict):
    symbol = event["s"]
    kind = event["e"]
    if kind == "kline":
        k = event["k"]
        key = symbol + "/" + k["i"]
        candles = state.setdefault("candles", {})
        # Keep the closed candle when a new interval starts between sends.
        recent = candles.setdefault(key, {})
        recent[k["t"]] = dict(time=k["t"], open=float(k["o"]), high=float(k["h"]),
                              low=float(k["l"]), close=float(k["c"]))
        if len(recent) > 2:
            del recent[min(recent)]
    else:
        quote = state.setdefault("quotes", {}).setdefault(symbol, {"symbol": symbol})
        if kind == "24hrTicker":
            quote.update(priceChangePercent=event["P"], highPrice=event["h"],
                         lowPrice=event["l"], quoteVolume=event["q"])
        # A delayed ticker must not undo a more recent trade.
        trade_id = event["t"] if kind == "trade" else event["L"]
        ids = state.setdefault("ids", {})
        if trade_id >= ids.get(symbol, -1):
            ids[symbol] = trade_id
            quote["lastPrice"] = event["p"] if kind == "trade" else event["c"]
    state["updated"] = max(state.get("updated", 0), event["E"])
