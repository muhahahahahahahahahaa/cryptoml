"""Diagnostic common prior from development only, distinct from cold threshold."""
from .replay import *
from paperlab.models import V
def stress():
    scores=pd.read_parquet(V/'scores/M3/logistic/2025-06.parquet',columns=['decision_time','score','valid'])
    if scores.decision_time.max()>=DEV:raise ValueError('lock')
    out=[]
    for date in DATES:
        t=ms(date)
        prior=scores[scores.valid & (scores.decision_time>=t-30*DAY)&(scores.decision_time<t)]
        if prior.decision_time.min()!=t-30*DAY:raise ValueError('prior coverage')
        def load(w):return pd.concat([pd.read_parquet(CACHE/(date+s+str(w)+'.parquet'),columns=['t','M3']).assign(s=s) for s in SYMS]).sort_values(['t','s']).reset_index(drop=True)
        def cuts(f):
            times=np.r_[prior.decision_time,f.t];values=np.r_[prior.score,f.M3]
            return np.repeat([np.quantile(values[(times>=u-30*DAY)&(times<u)&np.isfinite(values)],.995) for u in range(t,t+32*DAY,DAY)],96*7)
        base=load('stream');a=cuts(base);x=base.M3.to_numpy()
        for w in WINDOWS:
            f=load(w);b=cuts(f);y=f.M3.to_numpy()
            for s in SYMS:
                ix=np.flatnonzero((f.s==s).to_numpy());i=ix[np.argmin(abs(x[ix]-a[ix]))]
                out.append(dict(date=date,symbol=s,bars=w,eligible=len(ix),hits=(x[ix]>=a[ix]).sum(),cut_changes=(abs(a[ix]-b[ix])>1e-9).sum(),
                    decision_changes=((x[ix]>=a[ix])!=(y[ix]>=b[ix])).sum(),nearest_utc_ms=f.t.iat[i],ref_score=x[i],cold_score=y[i],ref_cut=a[i],cold_cut=b[i]))
    pd.DataFrame(out).to_csv(OUT/'m3_common_prior_sensitivity.csv',index=False)
if __name__=='__main__':stress()

