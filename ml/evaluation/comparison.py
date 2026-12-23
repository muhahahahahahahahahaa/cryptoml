import numpy as np
from ml.training.config import BLOCK_DAYS,SEED

def paired(times,difference,reps=1000):
    rng=np.random.default_rng(SEED)
    result={}
    for days in BLOCK_DAYS:
        _,i=np.unique(times//(days*86400000),return_inverse=True)
        totals=np.bincount(i,weights=difference)
        counts=np.bincount(i)
        estimates=[]
        for a in range(0,reps,50):
            ind=rng.integers(len(counts),size=(min(50,reps-a),len(counts)))
            estimates.extend(totals[ind].sum(1)/counts[ind].sum(1))
        result[f"lo_{days}d"],result[f"hi_{days}d"]=np.quantile(estimates,[.025,.975])
    return result
