"""Diagnostics on overlapping candidates. No portfolio accounting."""
import numpy as np
from scipy.stats import rankdata
from .core import CLASSES, costs, validate

DAY=86400000


def reliability(prob, hit):
    bins=np.minimum((prob*10).astype(int),9)
    n=np.bincount(bins,minlength=10)
    pred=np.bincount(bins,weights=prob,minlength=10)/np.maximum(n,1)
    obs=np.bincount(bins,weights=hit.astype(float),minlength=10)/np.maximum(n,1)
    gaps=abs(pred-obs)
    return (float(gaps@n/len(hit)),float(gaps.max()),
            [dict(bin=i,count=n[i],mean_prediction=pred[i] if n[i] else np.nan,
                  observed=obs[i] if n[i] else np.nan) for i in range(10)])


def discrimination(p,y):
    order=np.argsort(-p)
    a=p[order]
    end=np.r_[np.flatnonzero(np.diff(a)),len(a)-1]
    tp=np.cumsum(y[order])[end]
    fp=end+1-tp
    if not tp[-1] or not fp[-1]: return np.nan,np.nan
    auc=np.trapezoid(np.r_[0,tp],np.r_[0,fp])/(float(tp[-1])*fp[-1])
    ap=np.sum(np.diff(np.r_[0,tp])*tp/(end+1))/tp[-1]
    return auc,ap


def calibration(p,y,meta,store):
    validate(p)
    k=p.argmax(1)
    e,m,bins=reliability(p[np.arange(len(y)),k],k==y)
    for b in bins: store['bins'].append(dict(meta,target='confidence',**b))
    out=dict(meta,n=len(y),ece=e,mce=m,brier=0.,
             log_loss=-np.log(p[np.arange(len(y)),y].clip(1e-15)).mean())
    for i,name in enumerate(CLASSES):
        z=p[:,i]
        hit=y==i
        e,m,bins=reliability(z,hit)
        auc,ap=discrimination(z,hit)
        bs=np.mean((z-hit)**2)
        out['brier']+=bs
        if i==0: out.update(tp_auc=auc,tp_ap=ap)
        store['class'].append(dict(meta,target=name,n=len(z),brier=bs,ece=e,mce=m,
                                   roc_auc=auc,average_precision=ap))
        for b in bins: store['bins'].append(dict(meta,target=name,**b))
    store['fold'].append(out)


def bootstrap(times,net,mask,days,start,end,reps=400):
    # Each draw covers the same calendar blocks for every symbol.
    n=(end-start+DAY*days-1)//(DAY*days)
    ix=(times[mask]-start)//(DAY*days)
    counts=np.bincount(ix,minlength=n)
    if np.count_nonzero(counts)<4: return np.nan,np.nan
    sums=np.bincount(ix,weights=net[mask],minlength=n)
    rng=np.random.default_rng(9300+days)
    draws=rng.integers(n,size=(reps,n))
    den=counts[draws].sum(1)
    return np.quantile(sums[draws].sum(1)[den>0]/den[den>0],[.025,.975])


def stats(a,mask,eligible):
    n=int(mask.sum())
    count=int(eligible.sum())
    good=mask & np.isfinite(a['net_return'])
    r=a['net_return'][good]
    out=dict(eligible=count,selected=n,coverage=n/count if count else np.nan,
             realized=len(r),low_sample=len(r)<100)
    if not len(r): return out
    y=a['y'][good]
    g=a['gross_return'][good]
    ev=a['ev'][good]
    friction=sum(costs(g,a['side']))
    funding=g-r-friction
    neg=-r[r<0].sum()
    pos=r[r>0].sum()
    out.update(tp=np.mean(y==0),sl=np.mean(y==1),timeout=np.mean(y==2),
               gross=g.mean(),net=r.mean(),median=np.median(r),realized_r=a['net_r_multiple'][good].mean(),
               expected=ev.mean(),expected_r=a['er'][good].mean(),profit_factor=pos/neg if neg else np.nan,
               holding_minutes=a['holding_minutes'][good].mean(),mfe=a['mfe_percent'][good].mean(),
               mae=a['mae_percent'][good].mean(),funding=funding.mean(),cost=friction.mean(),
               positive_sum=pos,negative_sum=neg)
    return out


def ranking(ev,net):
    mask=np.isfinite(ev)&np.isfinite(net)
    if mask.sum()<3: return np.nan
    a,b=rankdata(ev[mask]),rankdata(net[mask])
    if np.ptp(a)==0 or np.ptp(b)==0: return np.nan
    return np.corrcoef(a,b)[0,1]

