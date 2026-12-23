from .selection import *
def run(scope,verify=False):
    tick=time.monotonic()
    sig=init(scope)
    root=ROOT/scope;r=REPORT/scope
    if scope=='full':require(load(ROOT/'pilot/replayed.json')['ok'],'pilot')
    frames={e:stream(scope,e) for e in ENTRIES}
    grid=GRID if scope=='full' else GRID[:1]
    tasks=[(e,p,cost,lat) for cost,lat in grid for p in [*REF,*[p for p in POL if p not in REF]] for e in ENTRIES]
    audit=[];checks=[]
    for i,(e,p,cost,lat) in enumerate(tasks,1):
        ev=events(frames[e],p)
        l,b,z,err=execute(scope,e,p,ev,sig,cost,lat,verify)
        audit.append(dict(entry=e,policy=p,cost=cost,latency=lat,trades=len(l),signals=len(z),rejected=(z.code>0).sum(),
            max_error=err,risk_minutes=b.risk_minutes.sum(),loss_minutes=b.loss_minutes.sum(),breach=b.breach.sum(),
            last_signal=z.signal.max(),last_exit=l.exit.max(),unresolved=l.unresolved.sum()))
        if i<=20:
            old=V1/scope/'runs'/f'{e}_{REF[p]}_1_1'
            require(valid(old,load(V1/scope/'replayed.json')['signature']),'baseline hash')
            a,d,q=read(old)
            require(len(l)==len(a),'count')
            dt=(a[['signal','entry','exit']]-l[['signal','entry','exit']]).abs().max().max()
            price=(a[['entry_price','exit_price']]-l[['entry_price','exit_price']]).abs().max().max()
            equity=(b.equity-d.equity).abs().max()
            diff=(q.portfolio!=z.code).sum()
            require(dt==0 and price<1e-8 and equity<1e-6 and diff==0,'reproduction')
            np.testing.assert_allclose(a.to_numpy(),l.to_numpy(),atol=1e-7,rtol=1e-10)
            checks.append(dict(entry=e,policy=p,reference=REF[p],trades=len(l),rejected=(z.code!=0).sum(),total=b.equity.iloc[-1]/1000-1,
                time_error=dt,price_error=price,equity_error=equity,rejection_diff=diff))
            if i==20 and not verify:csv(pd.DataFrame(checks),r/'baseline_reproduction.csv')
        if i%16==0:progress(i,len(tasks),tick)
    if scope=='full':
        seq=[]
        for e in ENTRIES:
            seq.extend(auxiliary(scope,e,frames[e],sig,verify))
            print('chronological and exclusions',e,flush=True)
        if not verify:csv(pd.DataFrame(seq),r/'walk_forward_selection.csv')
    if not verify:
        csv(pd.DataFrame(audit),r/'accounting_audit.csv')
        save(root/'replayed.json',dict(ok=True,count=len(tasks),seconds=time.monotonic()-tick,peak=psutil.Process().memory_info().peak_wset/2**20,signature=sig))
    print('Verified',scope,len(tasks),flush=True)
if __name__=='__main__':run(sys.argv[1],'--verify' in sys.argv)

