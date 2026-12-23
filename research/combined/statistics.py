"""Paired daily differences. All draws share start indices."""
from .config import *
def signs(mask):
    return np.array([np.prod([1 if i&bit else -1 for bit in [8,4,2,1] if mask&bit])/8 for i in range(16)])
def infer(port,matched):
    stats=[];effects=[]
    for e in ENTRIES:
        for p in list(POL)[1:]:
            x=port[e,p]-port[e,'P00']
            monthly=[np.prod(1+port[e,p][(DAYS>=a)&(DAYS<b)])-np.prod(1+port[e,'P00'][(DAYS>=a)&(DAYS<b)]) for a,b in zip(EDGES,EDGES[1:])]
            family=4 if p=='P15' else 56
            for block in [7,28]:
                lo,hi,raw=bootstrap(x,block)
                stats.append(dict(entry=e,policy=p,comparison='primary' if family==4 else 'exploratory',block=block,
                    delta_daily=x.mean(),low=lo,high=hi,raw_p=raw,adjusted=min(1.,raw*family),family=family,draws=10000,
                    positive_folds=np.mean(np.array(monthly)>0),worst_fold=min(monthly),median_fold=np.median(monthly),portfolios=64))
        for typ,group in [('daily_return',port),('matched_R_per_day',matched)]:
            values=np.stack([group[e,p] for p in POL])
            for mask in range(1,16):
                s=signs(mask)
                label=' x '.join(k for bit,k in zip([8,4,2,1],['SL','TP','hold','filter']) if bit&mask)
                x=(values*s[:,None]).sum(0)
                for block in [7,28]:
                    lo,hi,_=bootstrap(x,block)
                    effects.append(dict(entry=e,unit=typ,factor=label,order=mask.bit_count(),block=block,effect=x.mean(),
                        total_return_contrast=np.dot(s,np.prod(1+values,axis=1)-1) if typ=='daily_return' else np.nan,low=lo,high=hi))
    return pd.DataFrame(stats),pd.DataFrame(effects)

