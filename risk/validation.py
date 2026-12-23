import numpy as np
from .stop_loss import stop_loss
from .take_profit import targets

def barriers(f,entry,d,c):
    if (d not in (-1,1) or c.bars<=0 or c.latency_ms<0 or
        min(c.min_distance,c.tick,c.entry_fee,c.exit_fee,c.slippage,c.spread)<0 or
        min(c.stop_factor,c.target_factor)<=0):
        raise ValueError("Invalid configuration")
    sl = stop_loss(f,d,c)
    if c.tick:
        sl = d*np.floor(d*sl/c.tick)*c.tick
    tp = targets(f,entry,sl,d,c)
    if c.tick:
        tp = d*np.ceil(d*tp/c.tick)*c.tick
    ok = (entry>0)&(sl>0)&(d*(entry-sl)>0)&(d*(entry-sl)>=entry*c.min_distance)
    prev = entry
    for j,t in enumerate(tp.T):
        valid = (t>0)&np.isfinite(t)&(d*(t-prev)>0)
        if not j:
            ok &= valid
        t[~valid] = np.nan
        prev = t
    return sl,tp,ok
