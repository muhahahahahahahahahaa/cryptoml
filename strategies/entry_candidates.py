import numpy as np
from .config import RULES
from .trend_following import trend
from .pullback import pullback
from .breakout import breakout
from .retest import retest
from .reversal import bounce,rejection,reversal
from .mean_reversion import mean
from .volume_strategies import volume_breakout,cvd
from .futures_strategies import oi,funding

BASE = """open_time close_time open high low close ema_20 ema_50 tf1h_market_trend adx_14 atr_14
resistance_breakout support_breakdown support_retest resistance_retest near_support near_resistance
bullish_choch bearish_choch bb_lower bb_upper rsi_14 volume_ratio bullish_cvd_divergence bearish_cvd_divergence
last_swing_high last_swing_low support_1 support_2 support_3 resistance_1 resistance_2 resistance_3
vp_val vp_vah vp_poc""".split()
EXTRA = ["oi_change_4","return_1","funding_zscore"]
FUNCTIONS = (trend,pullback,breakout,retest,bounce,rejection,mean,volume_breakout,cvd,reversal,oi,funding)

def allowed(market):
    if market not in ("spot","futures"):
        raise ValueError(market)
    return BASE+(EXTRA if market=="futures" else [])

def matrix(frame,market):
    if not frame.columns.is_unique or set(frame)-set(allowed(market)):
        raise ValueError("Non-feature input")
    return frame.loc[:,allowed(market)].astype(float)

def candidates(frame,market,d,rules=RULES):
    if d not in (1,-1) or (market=="spot" and d<0):
        raise ValueError("Forbidden direction")
    f = matrix(frame,market)
    for fn in FUNCTIONS:
        name = fn.__name__
        if rules.get(name) is None or (market=="spot" and fn in (oi,funding)):
            continue
        mask = fn(f,d,rules[name])
        yield name,np.flatnonzero(mask.to_numpy()),f"{name} threshold={rules[name]} side={d}"

def ids(market,symbol,d,strategy,times):
    return market+"/"+symbol+"/15m/"+str(d)+"/"+strategy+"/"+times.astype(str)

