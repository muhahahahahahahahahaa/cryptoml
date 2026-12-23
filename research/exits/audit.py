from .config import *
from ml.retraining.portfolio import policies
from strategy_validation.sim import events

def stats():
    tab=pd.read_csv(VR/'statistical_validation.csv')
    rows=[]
    for metric,g in tab.groupby('metric'):
        np.testing.assert_allclose(np.minimum(1,g.p*len(g)),g.adjusted)
        if metric=='loss_reduction':
            a=pd.read_parquet(V/'loss.parquet')
            w=a[a.day>=COMMON//DAY].pivot(index='day',columns='model',values='ll').sort_index()
            x=(w.M0-w.M4).to_numpy()
        else:
            a=pd.read_parquet(V/'daily.parquet')
            w=a[a.policy=='top1'].pivot(index='day',columns='model',values='ret').sort_index()
            x=(w.M4-w.M0).to_numpy()
        for row in g[(g.model=='M4')&g.policy.isin(['logistic','top1'])].itertuples():
            lo,hi,p=bootstrap(x,row.block)
            np.testing.assert_allclose([lo,hi,p],[row.low,row.high,row.p],atol=1e-7)
            rows.append(dict(metric=metric,block=row.block,comparison='M4-M0',policy=row.policy,p=p,low=lo,high=hi,
                tests=len(g),minimum_raw=g.p.min(),minimum_adjusted=g.adjusted.min(),adjusted=min(1,p*len(g))))
    csv(pd.DataFrame(rows),REPORT/'audit/statistics.csv')

def run():
    start=time.monotonic()
    sig=source()
    stats()
    rows=[];frozen={}
    for m in ['M0','M1','M2','M3','M4']:
        files=sorted((V/'scores'/m/'logistic').glob('*.parquet'))
        f=pd.read_parquet(files,columns='decision_time asset fold valid risk score net cut p_tp p_sl p_timeout'.split())
        f=f[f.valid].sort_values(['decision_time','asset']).reset_index(drop=True)
        f['fold']=f.fold.str.replace('-','').astype(int)
        f['logistic']=f.score
        require(f.decision_time.max()<LOCK and not f.duplicated(['decision_time','asset']).any(),'clock')
        np.testing.assert_allclose(f.score*f.risk,f.net,atol=1e-10)
        masks=dict(policies(f,m))
        t=f.decision_time.to_numpy()
        common=t>=COMMON
        q=np.full(len(t),np.nan)
        s=f.score.to_numpy()
        for day in range(COMMON//DAY,LOCK//DAY):
            l,i,j=np.searchsorted(t,[(day-90)*DAY,day*DAY,(day+1)*DAY])
            if i-l>=500:q[i:j]=np.percentile(s[l:i],99)
        fixed=common&(s>.05)
        floor=fixed&(s>=q)
        for p,mask in [('fixed05',fixed),('floor90',floor)]:
            require(np.array_equal(masks[p]&common,mask),'routing')
        a,b=[verified_v2(m,p) for p in ['fixed05','floor90']]
        for z,mask in [(a,fixed),(b,floor)]:
            orders=events(f,mask)
            keys=np.r_[z[0].signal*10+z[0].asset,z[2].signal*10+z[2].asset]
            np.testing.assert_array_equal(np.sort(keys),np.sort(orders[:,0]*10+orders[:,1]))
        rows.append(dict(model=m,eligible=common.sum(),fixed=fixed.sum(),floor=floor.sum(),different=(fixed^floor).sum(),
             q99_min=np.nanmin(q),q99_max=np.nanmax(q),binding_days=len(np.unique(t[q>.05]//DAY)),ledger_equal=a[0].equals(b[0]),
             equity_equal=a[1].equals(b[1]),reject_equal=a[2].equals(b[2]),rejected=len(a[2]),trades=len(a[0])))
        hist=pd.DataFrame(dict(day=t[common]//DAY,q99=q[common])).groupby('day',as_index=False).first()
        hist['effective']=hist.q99.clip(lower=.05)
        csv(hist,REPORT/'audit'/(m+'.csv'))
        for key,(model,policy) in ENTRIES.items():
            if m!=model:continue
            ix=common&masks[policy]
            g=f[ix].copy().sort_values(['decision_time','score','asset'],ascending=[True,False,True])
            require(np.all((g.decision_time-START)%(15*M)==0),'signal alignment')
            g['signal']=(g.decision_time-START)//M
            p=ROOT/'frozen'/(key+'.parquet')
            parquet(g,p)
            frozen[key]=sha(p)
        progress(len(rows),5,start)
    tab=pd.DataFrame(rows)
    csv(tab,REPORT/'audit/threshold_audit.csv')
    print(tab.to_string(index=False))
    save(ROOT/'audit.json',dict(source=sig,files=frozen,seconds=time.monotonic()-start))
if __name__=='__main__':run()
