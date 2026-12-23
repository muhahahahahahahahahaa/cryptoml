import pandas as pd
import numpy as np
from .feature_registry import check

def fit(train):
    check(train.columns)
    return pd.DataFrame(dict(median=train.median(),mean=train.mean(),scale=train.std(ddof=0).replace(0,1)))

def apply(x,state,impute=False,scale=False,flags=()):
    check(state.index)
    a = x[state.index].copy()
    indicators = a[list(flags)].isna().add_suffix("__missing")
    if impute:
        if state["median"].isna().any():
            raise ValueError("No observed training value")
        a = a.fillna(state["median"])
    if scale:
        a = (a-state["mean"])/state.scale
    return pd.concat([a,indicators],axis=1)
