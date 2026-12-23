import numpy as np
import pandas as pd
from .feature_registry import EVENT

def coverage(x,t,segments):
    # Descriptive evidence only. Never consumed by selection.
    year = pd.to_datetime(t,unit="ms",utc=True).year
    rows = []
    for k,v in x.items():
        missing = v.isna().to_numpy()
        event = k in EVENT or k.startswith(("support_","resistance_","vp_hvn","vp_lvn","last_swing"))
        aux = k.startswith(("oi","funding","top_","global_","taker_","premium","basis","spot_futures","mark_","price_oi","position_","long_short"))
        initial = np.logical_and.accumulate(missing)
        warm = missing & ~pd.Series(~missing).groupby(segments).cummax().to_numpy()
        for y in np.unique(year):
            a,b = year.searchsorted([y,y+1])
            n = int(missing[a:b].sum())
            hist = int(initial[a:b].sum()) if aux else 0
            w = int(warm[a:b].sum()) if not event and not aux else 0
            rows.append((y,k,b-a,n,100*n/(b-a),hist,w,n if event else 0,n-hist if aux else 0,
                         n-w if not event and not aux else 0))
    return pd.DataFrame(rows,columns="year feature rows missing missing_percent initial_aux_na leading_segment_na event_or_structural_na other_aux_na other_undefined".split())
