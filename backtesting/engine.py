"""Frozen scenarios, checksummed checkpoints, independent cash reconciliation."""
from .markets import *
from .execution import LEDGER,DAILY,REASONS,EXITS,simulate
from dataclasses import replace
import argparse
from functools import lru_cache
import numba

def filters():
    # Research constraints only. No current exchange filter is treated as historical.
    spot=[(.01,.00001),(.01,.0001),(.00001,1),(1e-8,1),(.01,.001),(.0001,.1),(.01,.01)]
    fut=[(.1,.001,50),(.01,.001,20),(.00001,1,5),(.000001,1,5),(.01,.01,5),(.0001,.1,5),(.01,.01,5)]
    return np.array([(t,q,q,10) for t,q in spot]+[(t,q,q,n) for t,q,n in fut])

def clock():
    return int((pd.Timestamp('2022-06-01',tz='UTC').value//10**6-START)//M)

def gate():
    frozen=setup()
    a=load(OUT/'audit.json')
    require(a['files']==156 and frozen==a['config'] and a['audit']==sha(REPORT/'source_audit.csv'),'EV audit')
    r=pd.read_csv(REPORT/'execution_audit.csv')
    require(len(r)==2064 and r.decision_time.max()<LOCK,'realized audit')
    sig=[frozen,sha(REPORT/'execution_audit.csv'),a['audit']]
    for file in ('config','engine','execution','markets','signals'):
        sig.append(sha(Path('backtesting',file+'.py')))
    scores=sorted((OUT/'scores').rglob('*.parquet'))
    require(len(scores)==50,'missing scores')
    for path in scores+[OUT/'minutes'/f'{i}.npy' for i in range(14)]:
        cp=load(path.with_suffix('.json'))
        require(sha(path)==cp['sha'],'fingerprint '+str(path))
        sig.append(cp)
    return fingerprint(sig)

@lru_cache(maxsize=2)
def read_scores(v,m):
    files=sorted((OUT/'scores'/v/m).glob('*.parquet'))
    return pd.concat([pd.read_parquet(p) for p in files],ignore_index=True)

@lru_cache(maxsize=30)
def select(plan,method,pilot):
    v,m,cut=PLANS.get(plan,PLANS['A'])
    f=read_scores(v,m)
    if pilot:f=f[f.asset%7==0]
    score=f[method]
    if plan=='cash': mask=np.zeros(len(f),bool)
    elif plan=='hold': mask=(f.asset==0)&(f.decision_time>START)
    elif plan=='all': mask=np.ones(len(f),bool)
    elif plan=='random':mask=np.random.default_rng(9300).random(len(f))<.00462
    elif plan=='technical':mask=f['mean']
    elif cut=='top1':mask=f[method+'_top']
    elif cut=='mean':mask=f['mean']&(score>0)
    else:mask=score>cut
    a=f.loc[mask,['decision_time','asset','risk','fold',method]].copy()
    if plan=='hold':a=a.sort_values('decision_time').head(1)
    a['decision_time']=(a.decision_time-START)//M
    a.insert(2,'side',1 if v.endswith('long') else -1)
    if plan in ('all','random','technical','hold'): a[method]=0.
    return a.to_numpy(float)

def orders(plan,method,pilot):
    parts={'combined':'ADH','futures':'DH'}.get(plan,[plan])
    x=np.concatenate([select(p,method,pilot) for p in parts])
    require(np.isfinite(x).all() and np.all((x[:,0]>=0)&(x[:,0]<N)),'event clock')
    return x[np.lexsort((x[:,1],-x[:,5],x[:,0]))]

def scenarios(pilot):
    for plan in [*PLANS,'futures','combined','cash','hold','all','random','technical']:
        yield plan,'logistic','base',Risk()
    if pilot:return
    for plan in ('A','D'):
        for method in ('raw','prior'):
            yield plan,method,'base',Risk()
    for plan in ('A','D','combined'):
        for name,updates in SENS.items():
            if plan=='A' and ('maintenance' in name or 'lev' in name):continue
            yield plan,'logistic',name,replace(Risk(),**updates)

def reconcile(b,l,c,first,hold=False):
    require(np.isfinite(b.to_numpy()).all() and (b.cash>=-1e-6).all(),'cash')
    np.testing.assert_allclose(b.cash+b.reserved+b.unrealized,b.equity,rtol=0,atol=1e-6)
    require(abs(b.reserved.iloc[-1])<1e-6 and abs(b.unrealized.iloc[-1])<1e-6,'flat')
    bal=c.initial+np.zeros(len(b))
    if len(l):
        require((l.signal<l.entry).all() and (l.entry<=l.exit).all() and (l.exit<N).all(),'timing')
        require(((l.asset>=7)|(l.side==1)).all(),'spot')
        gross=(l.exit_price-l.entry_price)*l.qty*l.side
        charge=(l.entry_price+l.exit_price)*l.qty*.0006*c.costs
        np.testing.assert_allclose(gross-charge-l.funding+l.adjustment,l.net,atol=1e-8)
        np.testing.assert_allclose(l.qty*l.entry_price/np.where(l.asset>=7,c.leverage,1.),l.margin,atol=1e-8)
        day_in=(l.entry.to_numpy(int)-first)//1440
        day_out=(l.exit.to_numpy(int)-first)//1440
        fees=l.entry_price*l.qty*.0006*c.costs
        flows=np.bincount(day_in,weights=-fees,minlength=len(b))+np.bincount(day_out,weights=l.net+fees,minlength=len(b))
        bal+=np.cumsum(flows)
        margin=np.cumsum(np.bincount(day_in,weights=l.margin,minlength=len(b))-np.bincount(day_out,weights=l.margin,minlength=len(b)))
        np.testing.assert_allclose(margin,b.reserved,rtol=0,atol=1e-6)
        for _,g in l.groupby(l.asset%7):
            require(np.all(g.entry.to_numpy()[1:]>g.exit.to_numpy()[:-1]),'position overlap')
    err=np.max(np.abs(bal+b.unrealized.to_numpy()-b.equity.to_numpy()))
    require(err<1e-6,'daily ledger reconciliation')
    return float(err)

def run(scope,action):
    t=time.monotonic()
    sig=gate()
    pilot=scope=='pilot'
    root=OUT/scope
    if not pilot:
        require(load(OUT/'pilot/verified.json')['signature']==sig,'pilot verification required')
    jobs=list(scenarios(pilot))
    tapes_list=numba.typed.List()
    for a in tapes():tapes_list.append(a)
    summary=[]
    for i,(plan,method,stress,c) in enumerate(jobs):
        name=f'{plan}_{method}_{stress}'
        folder=root/name
        cp=folder/'checkpoint.json'
        files=[folder/(k+'.parquet') for k in ['trades','equity','rejects']]
        first=clock() if plan in ('D','F','G','H','futures') else 0
        tick=time.monotonic()
        sign=fingerprint([name,asdict(c),sig,scope])
        if action!='run' and cp.exists():
            j=load(cp)
            require(j['signature']==sign and [sha(p) for p in files]==j['sha'],'checkpoint drift')
            l,b=(pd.read_parquet(p) for p in files[:2])
            reconcile(b,l,c,first)
        else:
            require(action!='verify','missing run')
            e=orders(plan,method,pilot)
            q=np.array(list(asdict(c).values()),float)
            trade,bars,reject=simulate(tapes_list,e,filters(),q,first,N,plan=='hold')
            l=pd.DataFrame(trade,columns=LEDGER)
            b=pd.DataFrame(bars,columns=DAILY)
            err=reconcile(b,l,c,first)
            no=reject>0
            reasons=pd.DataFrame(e[no,:3].astype('int32'),columns=['signal','asset','side'])
            reasons['code']=reject[no]
            require(len(l)+no.sum()==len(e),'order count')
            for df,p in zip((l,b,reasons),files):parquet(df,p)
            j=dict(signature=sign,sha=[sha(p) for p in files],seconds=time.monotonic()-tick,
                   peak=psutil.Process().memory_info().peak_wset,name=name,trades=len(l),first=first,
                   rejected=int(no.sum()),balance=b.equity.iloc[-1],error=err)
            save(cp,j)
            del trade,bars,e,reasons
        summary.append(j)
        print(name,j['trades'],round(j['balance'],4),flush=True)
        progress(i+1,len(jobs),t)
    save(root/('verified.json' if action=='verify' else 'run.json'),
         dict(signature=sig,seconds=time.monotonic()-t,peak=psutil.Process().memory_info().peak_wset,results=summary))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['resume','run','verify'])
    p.add_argument('--scope',required=True,choices=['pilot','full'])
    a=p.parse_args()
    run(a.scope,a.action)

