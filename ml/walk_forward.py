import pandas as pd
from .config import CFG,ms
from .purging import purged

def calendar(market,c=CFG):
    # The first Futures contract began in September 2019.
    first = pd.Timestamp(c.start if market=="spot" else "2019-09-01")
    if min(c.step_months,c.validation_months,c.minimum_training_months,c.final_holdout_months)<=0 or (
            c.rolling_months and c.rolling_months<c.minimum_training_months):
        raise ValueError("Invalid calendar")
    v = first+pd.DateOffset(months=c.minimum_training_months)
    if market=="futures":
        v += pd.DateOffset(months=3)
    else:
        v += pd.DateOffset(months=6)
    while True:
        end = v+pd.DateOffset(months=c.validation_months)
        if ms(end)>c.lock:
            break
        start = max(first,v-pd.DateOffset(months=c.rolling_months)) if c.rolling_months else first
        yield v.strftime("%Y-%m"),ms(start),ms(v),ms(end)
        v += pd.DateOffset(months=c.step_months)

def split(times,ends,fold,c=CFG):
    name,start,v,end = fold
    if end>c.lock:
        raise ValueError("Final period locked")
    train,purge = purged(times,ends,start,v,c.safety_ms)
    validation,censored = purged(times,ends,v,end)
    return train,validation,purge,censored

