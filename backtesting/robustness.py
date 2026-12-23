"""Retrospective, fully resimulated exclusions. Never select a trading rule here."""
from .engine import *
from .metrics import performance

def rerun():
    sig=gate()
    require(load(OUT/'full/verified.json')['signature']==sig,'verify full first')
    data=numba.typed.List()
    for z in tapes():data.append(z)
    rows=[]
    start=time.monotonic()
    for i,plan in enumerate(['A','B','C','D','E','F','G','H','combined']):
        e=orders(plan,'logistic',False)
        d=OUT/'full'/(plan+'_logistic_base')
        l=pd.read_parquet(d/'trades.parquet')
        first=load(d/'checkpoint.json')['first']
        best=l.groupby('fold').net.sum().idxmax()
        star=l.groupby(l.asset%7).net.sum().idxmax()
        ids=e[:,1]%7
        masks=dict(without_2020_12=e[:,4]!=202012,without_best_fold=e[:,4]!=best,
                   without_best_symbol=ids!=star,without_DOGE_SHIB=(ids!=2)&(ids!=3))
        masks.update({'without_'+s:ids!=j for j,s in enumerate(SPOT)})
        c=Risk()
        for key,keep in masks.items():
            t,b,r=simulate(data,e[keep],filters(),np.array(list(asdict(c).values()),float),first,N)
            f=pd.DataFrame(t,columns=LEDGER)
            eq=pd.DataFrame(b,columns=DAILY)
            err=reconcile(eq,f,c,first)
            rows.append(dict(plan=plan,diagnostic=key,best_fold=best,best_symbol=SPOT[int(star)],
                        final=eq.equity.iloc[-1],trades=len(f),max_dd=eq.peak_drawdown.max(),error=err))
        progress(i+1,9,start)
    csv(pd.DataFrame(rows),'exclusion_replays')
    print('peak',psutil.Process().memory_info().peak_wset)
if __name__=='__main__':rerun()
