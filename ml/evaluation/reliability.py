import numpy as np

def bins(p,y,quantile=False):
    edges=np.unique(np.quantile(p,np.arange(11)/10)) if quantile else np.arange(11)/10
    if len(edges)<3: return [],np.nan
    idx=np.searchsorted(edges[1:-1],p,side="right")
    out=[]
    error=0.
    for j,(a,b) in enumerate(zip(edges,edges[1:])):
        ix=idx==j
        n=int(ix.sum())
        pred=p[ix].mean() if n else np.nan
        obs=y[ix].mean() if n else np.nan
        if n: error+=abs(pred-obs)*n
        out.append(dict(bin=j,lower=a,upper=b,count=n,mean_prediction=pred,observed=obs,gap=pred-obs))
    return out,error/len(p)
