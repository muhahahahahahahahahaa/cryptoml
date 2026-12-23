"""Parse native events. Missing observations remain null."""
import io
import numpy as np
import pandas as pd
from collectors.futures_config import MEASURES,PRICES
from collectors.futures_rest import Failure

PRICE = ["open_time","open","high","low","close","volume","close_time","quote_asset_volume",
         "number_of_trades","taker_buy_volume","taker_buy_quote_volume","ignore"]
METRIC_HEADER = "create_time symbol sum_open_interest sum_open_interest_value count_toptrader_long_short_ratio sum_toptrader_long_short_ratio count_long_short_ratio sum_taker_long_short_vol_ratio".split()
FUNDING = ["event_time","funding_interval_hours","funding_rate"]


def epoch(s):
    a = pd.to_numeric(s,errors="raise")
    if a.isna().any() or (a%1!=0).any():
        raise ValueError("Invalid epoch")
    x = a.astype("int64")
    if x.between(10**15,10**16-1).all():
        return x//1000
    if x.between(10**12,10**13-1).all():
        return x
    raise ValueError("Unexpected timestamp units")


def parse(kind,symbol,rows,archive=False):
    try:
        if archive:
            header = rows.splitlines()[0].decode("utf-8-sig").strip().lower().split(",")
            named = header[0] in ("open_time","calc_time","create_time")
            if named:
                expected = (METRIC_HEADER if kind=="metrics" else
                    ["calc_time","funding_interval_hours","last_funding_rate"] if kind=="funding" else
                    "open_time open high low close volume close_time quote_volume count taker_buy_volume taker_buy_quote_volume ignore".split())
                if header!=expected:
                    raise ValueError(str(header))
            f = pd.read_csv(io.BytesIO(rows),header=None,skiprows=int(named))
        else:
            f = pd.DataFrame(rows)
        if f.empty:
            raise ValueError("Empty source")
        if kind in PRICES:
            f.columns = PRICE
            f = f.drop(columns="ignore")
            for k in ("open_time","close_time"):
                f[k] = epoch(f[k])
            f["event_time"] = f.close_time
        elif kind=="funding":
            if archive:
                f.columns = FUNDING
            else:
                f = f.rename(columns={"fundingTime":"event_time","fundingRate":"funding_rate"})
                f["funding_interval_hours"] = np.nan
                f = f[FUNDING]
            f["event_time"] = epoch(f.event_time)
        elif archive:
            f.columns = ["event_time","symbol",*MEASURES]
            if not f.symbol.eq(symbol).all():
                raise ValueError("Cross-symbol metrics")
            f = f.drop(columns="symbol")
            f["event_time"] = pd.to_datetime(f.event_time,utc=True,format="mixed").dt.as_unit("ms").astype("int64")
        else:
            fields = {"open_interest":{"sumOpenInterest":"open_interest","sumOpenInterestValue":"open_interest_value"},
                      "taker_ratio":{"buySellRatio":"taker_ratio"}}.get(kind,{"longShortRatio":kind})
            f = f[["timestamp",*fields]].rename(columns=dict(fields,timestamp="event_time"))
            f["event_time"] = epoch(f.event_time)
        for k in f.columns:
            if k not in ("open_time","close_time","event_time"):
                f[k] = pd.to_numeric(f[k],errors="raise").astype(float)
        f["available_time"] = f.event_time+(300000 if kind not in (*PRICES,"funding") else 1)
        return f
    except (ValueError,KeyError,IndexError,TypeError,OverflowError) as exc:
        raise Failure("invalid_schema",exc) from exc

