import numpy as np
import pandas as pd
from ml.feature_selection import select

def audit(X,cols,original):
    result=[]
    for n in (10000,50000):
        if len(X)<n: continue
        idx=np.linspace(0,len(X)-1,n,dtype=int)
        state=select(pd.DataFrame(X[idx].astype(float),columns=cols))[0]
        a,b=set(original),set(state.feature[state.selected])
        result.append(dict(sample=n,jaccard=len(a&b)/len(a|b),added=sorted(b-a),removed=sorted(a-b)))
    return result
