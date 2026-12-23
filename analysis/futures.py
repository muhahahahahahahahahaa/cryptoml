"""USD-M validators and decision-time alignment. Prices remain in native units until comparison."""
import numpy as np
import pandas as pd
from analysis.data_quality import Gate
from collectors.futures_config import MINUTE,PRICES,MEASURES


def validate(f,kind,meta,cutoff):
    t = f.open_time if kind in PRICES else f.event_time
    q = pd.DataFrame({"event_time":f.event_time,"available_time":f.available_time})
    q["duplicate"] = t.duplicated()
    q["before_listing"] = t<meta["onboard_date"]
    q["unclosed"] = f.available_time>cutoff
    if kind=="klines":
        gate = Gate(meta["futures_symbol"],"1m",cutoff,market="usdm")
        flags = gate.update(f)
        for name in ("off_grid","invalid_close","non_increasing","invalid_ohlc","negative_volume",
                     "impossible_taker","inconsistent_trades","non_finite","repeated_minute"):
            q[name] = flags[name]
        q["invalid_quote_buy"] = (~np.isfinite(f.taker_buy_quote_volume)|(f.taker_buy_quote_volume<0)|
                                  (f.taker_buy_quote_volume>f.quote_asset_volume+1e-7))
    elif kind in PRICES:
        q["off_grid"] = t%MINUTE!=0
        q["invalid_close"] = f.close_time!=t+MINUTE-1
        q["invalid_ohlc"] = ((f.low>np.minimum(f.open,f.close))|(f.high<np.maximum(f.open,f.close))
                            |((f.low<=0)&(kind!="premium_index")))
        q["non_finite"] = ~np.isfinite(f[["open","high","low","close"]]).all(axis=1)
    elif kind=="funding":
        q["non_finite"] = ~np.isfinite(f.funding_rate)
        q["invalid_interval"] = f.funding_interval_hours.notna() & ((f.funding_interval_hours<=0)|
                                    ~np.isfinite(f.funding_interval_hours))
    else:
        q["off_grid"] = t%300000!=0
        q["all_missing"] = f[MEASURES].isna().all(axis=1)
        for name in MEASURES:
            f.loc[~np.isfinite(f[name])|(f[name]<0),name] = np.nan
        q["all_missing"] = f[MEASURES].isna().all(axis=1)
    q["backward"] = t.diff()<0
    q["valid"] = ~q.iloc[:,2:].any(axis=1)
    if kind=="funding":
        q["sequence_break"] = (f.funding_interval_hours.notna() & t.diff().notna() &
                               ((t.diff()-f.funding_interval_hours*3600000).abs()>60000))
    else:
        q["sequence_break"] = t.diff()!=(MINUTE if kind in PRICES else 300000)
    restart = q.valid & (q.sequence_break|~q.valid.shift(1,fill_value=False))
    q["segment"] = np.where(q.valid,restart.cumsum(),-1)
    return q


def aggregate(f,tf):
    rules = {"5m":"5min","15m":"15min","30m":"30min","1h":"h","4h":"4h","1d":"D","1w":"W-MON","1mo":"MS"}
    x = f.set_index(pd.to_datetime(f.open_time,unit="ms",utc=True))
    agg = dict(open="first",high="max",low="min",close="last",volume="sum",quote_asset_volume="sum",
               number_of_trades="sum",taker_buy_volume="sum",taker_buy_quote_volume="sum",available_time="max")
    g = x.resample(rules[tf],closed="left",label="left")
    a = g.agg(agg)
    a["observed"] = g.size()
    a["open_time"] = a.index.as_unit("ms").asi8
    a["close_time"] = (a.index+pd.tseries.frequencies.to_offset(rules[tf])).as_unit("ms").asi8-1
    a["complete"] = a.observed*MINUTE==a.close_time+1-a.open_time
    a.loc[~a.complete,list(agg)] = np.nan
    return a[a.observed>0].reset_index(drop=True)


def align(decisions,source,column,freshness_ms):
    if source.empty:
        return np.full(len(decisions),np.nan)
    ordered = source.sort_values("available_time")
    times = ordered.available_time.to_numpy()
    d = np.asarray(decisions)
    pos = np.searchsorted(times,d,side="right")-1
    valid = (pos>=0)&(d-times[pos]<=freshness_ms)&(ordered.event_time.to_numpy()[pos]<=d)
    return np.where(valid,ordered[column].to_numpy()[pos],np.nan)


def compare(trade,spot,mark,index,multiplier):
    if multiplier<=0 or not np.isfinite(multiplier):
        raise ValueError("Unverified contract multiplier")
    d = trade.close_time.to_numpy()+1
    out = pd.DataFrame(dict(decision_time=d,futures_close=trade.close.to_numpy()/multiplier,
                            spot_close=align(d,spot,"close",0)))
    out["basis_absolute"] = out.futures_close-out.spot_close
    out["basis_percent"] = 100*out.basis_absolute/out.spot_close
    m,i = align(d,mark,"close",0)/multiplier,align(d,index,"close",0)/multiplier
    out["mark_index_spread"] = m-i
    out["mark_index_spread_percent"] = 100*(m-i)/i
    return out

