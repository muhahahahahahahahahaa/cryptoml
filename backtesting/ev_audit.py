"""Audit immutable primary OOF before constructing any portfolios."""
from .config import *
from ml.calibration.engine import targets,joined,prediction,stream_jobs,source_check
from ml.calibration.core import fit
from scipy.stats import rankdata,spearmanr
from threadpoolctl import threadpool_limits
import psutil

def ranks(a):
    if len(a)<4:return [np.nan]*4
    z=rankdata(a,axis=0)
    with np.errstate(invalid='ignore'):
        r=np.corrcoef(z.T)
    return [r[0,2],r[1,3],r[0,3],r[1,2]]

def audit():
    freeze=setup()
    t=time.monotonic()
    source=source_check()
    rows=[]; checks=[]; top=[]
    jobs=[(v,m,fs) for (e,v,m),fs in stream_jobs(False).items() if e=='primary']
    last=None
    for i,(v,m,folds) in enumerate(jobs):
        if last!=v:
            tar=targets(v,False);last=v
        history=[]
        side=1 if v.endswith('long') else -1
        for fold in folds:
            name,_,start,end=fold
            src,digest=prediction('primary',v,m,fold,False)
            y=joined(src,tar)
            if history:
                h=pd.concat(history,ignore_index=True)
                path=CAL/v/m/(name+'.parquet')
                j=load(path.with_suffix('.json'))
                require(sha(path)==j['sha'] and h.label_end_time.max()<start and end<=LOCK,'audit hash or clock')
                f=pd.read_parquet(path)
                require(not f.duplicated(['symbol','decision_time']).any(),'duplicates')
                for k in ['symbol','decision_time','label_end_time','y','risk','net_return','gross_return','net_r_multiple']:
                    pd.testing.assert_series_equal(f[k],y[k],check_dtype=False)
                np.testing.assert_allclose(f[['raw_'+k for k in PROBS]],y[list(PROBS)])
                # Independent class-conditional signed payoffs and round-trip drag.
                hr=h.gross_return/h.risk
                means=hr.groupby(h.y).mean().to_numpy()
                funding=(h.gross_return-h.net_return-.0006*(2+side*h.gross_return)).mean() if v!='spot_long' else 0.
                np.testing.assert_allclose(f.expected_funding,funding,atol=1e-12)
                hp=h[list(PROBS)].to_numpy()
                ix=np.linspace(0,len(f)-1,64,dtype=int)
                pay=f.risk.to_numpy()[:,None]*means
                np.testing.assert_allclose(pay,f[['expected_tp_return','expected_sl_return','expected_timeout_return']],atol=1e-12)
                for method,fn in zip(METHODS,fit(hp,h.y.to_numpy())):
                    q=f[[method+'_'+k for k in PROBS]].to_numpy()
                    np.testing.assert_allclose(fn(y[list(PROBS)].to_numpy()[ix]),q[ix],atol=2e-6)
                    gross=q[ix]@means*f.risk.to_numpy()[ix]
                    net=gross-.0006*(2+side*gross)-funding
                    er=f[method+'_expected_net_r'].to_numpy()
                    en=f[method+'_expected_net_return'].to_numpy()
                    np.testing.assert_allclose(en[ix],net,atol=1e-8)
                    np.testing.assert_allclose(er[ix],net/f.risk.to_numpy()[ix],atol=1e-6)
                    old=fn(hp)
                    g=(old@means)*h.risk
                    old_r=(g-.0006*(2+side*g)-funding)/h.risk
                    cuts=np.quantile(old_r,[.8,.9,.95,.99,*np.arange(1,10)/10])
                    original=j['cuts'][method]
                    np.testing.assert_allclose(cuts,original[:4]+original[5:],atol=1e-6)
                    a=np.column_stack((en,er,f.net_return,f.net_r_multiple))
                    valid=np.isfinite(a).all(1)
                    groups={'ALL':np.arange(len(a)),**f.groupby('symbol').indices}
                    for s,idx in groups.items():
                        sub=idx[valid[idx]]
                        for vol,which in [('all',sub),('high',sub[f.risk.to_numpy()[sub]>=.01]),('low',sub[f.risk.to_numpy()[sub]<.01])]:
                            b=a[which]
                            r=ranks(b)
                            if s=='ALL' and vol=='all':
                                np.testing.assert_allclose(r[3],spearmanr(b[:,1],b[:,2]).statistic,atol=1e-10)
                            trimmed=ranks(b[np.abs(b[:,2])<=np.quantile(np.abs(b[:,2]),.99)])[3] if len(b)>9 else np.nan
                            rows.append([v,v.split('_')[0],v.split('_')[-1],m,name,method,s,vol,len(b),*r,trimmed])
                    if (v,m,method)==('spot_long','catboost','logistic'):
                        sel=(er>=original[3]) & valid
                        top.append([name,len(f),sel.sum(),a[sel,2].sum(),a[sel,3].sum(),original[3]])
                checks.append(dict(variant=v,model=m,fold=name,rows=len(f),missing=int((~valid).sum()),
                    samples=len(ix),max_fit=int(h.label_end_time.max()),start=start,end=end,raw_sha=digest,sha=j['sha']))
            z=y[np.isfinite(y.risk)&(y.risk>=.0001)&(y.risk<.5)]
            history.append(z.iloc[np.linspace(0,len(z)-1,min(4096,len(z)),dtype=int)].copy())
        progress(i+1,len(jobs),t)
    csv(pd.DataFrame(rows,columns='variant market direction model fold method symbol volatility n expected_vs_net expected_r_vs_realized_r expected_vs_realized_r expected_r_vs_net trim99'.split()),'ev_audit')
    csv(pd.DataFrame(checks),'source_audit')
    csv(pd.DataFrame(top,columns='fold eligible selected net_sum r_sum cutoff'.split()),'candidate_A')
    save(OUT/'audit.json',dict(source=source,config=freeze,seconds=time.monotonic()-t,peak=psutil.Process().memory_info().peak_wset,
                               files=len(checks),audit=sha(REPORT/'source_audit.csv')))
if __name__=='__main__':
    with threadpool_limits(1): audit()
