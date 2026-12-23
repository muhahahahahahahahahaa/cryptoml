"""Supplementary exposure control. Shift A's clusters together with weekly random delays."""
from .engine import *
from .metrics import performance

def controls():
    require(gate()==load(OUT/'full/verified.json')['signature'],'verification')
    e=orders('A','logistic',False)
    f=read_scores('spot_long','catboost').copy()
    f['minute']=(f.decision_time-START)//M
    f=f.set_index(['minute','asset'])
    tape=numba.typed.List()
    for a in tapes():tape.append(a)
    c=Risk()
    rng=np.random.default_rng(9300)
    rows=[]
    for i in range(32):
        z=e.copy()
        week=z[:,0].astype(int)//10080
        z[:,0]+=15*rng.integers(1,97,week.max()+1)[week]
        a=f.reindex(pd.MultiIndex.from_arrays([z[:,0],z[:,1]]))
        z[:,3]=a.risk
        z[:,4]=a.fold
        z[:,5]=0
        z=z[np.isfinite(z[:,3])]
        z=z[np.lexsort((z[:,1],z[:,0]))]
        l,b,r=simulate(tape,z,filters(),np.array(list(asdict(c).values()),float),0,N)
        trades=pd.DataFrame(l,columns=LEDGER)
        eq=pd.DataFrame(b,columns=DAILY)
        error=reconcile(eq,trades,c,0)
        rows.append(dict(draw=i,signals=len(z),trades=len(l),exposure=eq.minutes.mean()/1440,
                         utilization=eq.utilization.mean(),final=eq.equity.iloc[-1],error=error))
    csv(pd.DataFrame(rows),'random_cluster_control')

if __name__=='__main__':controls()
