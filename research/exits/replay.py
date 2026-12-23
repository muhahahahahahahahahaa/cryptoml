"""Reproduce V2 before evaluating the preregistered alternatives."""
from .config import *
from .kernel import simulate,matched,COLUMNS,CODES
from backtesting.execution import DAILY
from dataclasses import replace
import numba

BUFFER=.2
MIN_ATR=.5
MAX_ATR=5.
BASE=Risk()
def registry():
    plans={'base':(BASE,0,0.)}
    for atr in (1.,2.,2.5):plans[f'sl{atr:g}']=(replace(BASE,stop=atr/1.5),0,0.)
    for tp in (1,1.5,2.5,3,4):plans[f'tp{tp}']=(replace(BASE,target=tp),0,0.)
    for h in (30,60,120,360,480,720):plans[f'hold{h}']=(replace(BASE,hold=h),0,0.)
    for cost in (.10,.15,.20):plans[f'cost{cost:.2f}']=(BASE,0,cost)
    for i,key in enumerate('swing support resistance invalidate be be_fee trail half ladder half_be reversal time_only'.split(),1):
        plans[key]=(BASE,i,0.)
    return plans
PLANS=registry()
STRESS=['base','sl2','tp3','hold120','support','be_fee','trail','half','cost0.15']
def schedule(scope):
    for entry in ENTRIES:yield entry,'base',BASE,0,0.
    for name,(c,m,cap) in PLANS.items():
        if name=='base':continue
        for entry in ENTRIES:yield entry,name,c,m,cap
    if scope=='full':
        for name in STRESS:
            c,m,cap=PLANS[name]
            for alt in [replace(c,costs=1.5),replace(c,costs=2.),replace(c,latency=2),replace(c,latency=5)]:
                for entry in ENTRIES:yield entry,name,alt,m,cap

@lru_cache(None)
def tape():
    xs=numba.typed.List()
    for a in range(7):
        x=np.load(OUT/'minutes'/f'{a}.npy',mmap_mode='r')
        require(x.shape==(N,9),'tape shape')
        xs.append(x)
    return xs
def frozen(scope):
    j=load(ROOT/'audit.json')
    require(source()==j['source'],'audit changed')
    for key,h in j['files'].items():require(sha(ROOT/'frozen'/(key+'.parquet'))==h,'stream')
    stamp=gate()
    require(stamp==load(OUT/'full/verified.json')['signature'],'engine')
    return fingerprint([stamp,j,scope,sha(Path(__file__)),sha(Path(__file__).with_name('kernel.py'))])

def folder(scope,e,name,c):
    return ROOT/scope/'runs'/f'{e}_{name}_{c.costs:g}_{c.latency}'
def valid(d,sig):
    if not (d/'complete.json').exists():return False
    cp=load(d/'complete.json')
    require(cp['signature']==sig and all(sha(d/p)==h for p,h in cp['hashes'].items()),'checkpoint '+str(d))
    return True
def reconcile(l,b,c):
    np.testing.assert_allclose(b.equity,b.cash+b.reserved+b.unrealized,atol=1e-7)
    require(b.cash.min()>=-1e-6 and abs(b.reserved.iloc[-1])<1e-6,'cash')
    flow=np.zeros(len(b))
    if len(l):
        require((l.signal+c.latency==l.entry).all() and (l.exit<N).all() and (l.entry<=l.exit).all() and (l.remaining==0).all(),'timing')
        notional=l.qty*l.entry_price
        fee=.0006*c.costs
        np.add.at(flow,(l.entry.to_numpy(int)-FIRST)//1440,-fee*notional)
        total=notional.copy()
        for n in range(1,4):
            at=l[f'fill{n}_at'].to_numpy(int)
            q=l[f'fill{n}_qty'];p=l[f'fill{n}_px']
            total+=q*p
            np.add.at(flow,np.maximum(0,at-FIRST)//1440,q*(p-l.entry_price-fee*p))
        np.testing.assert_allclose(l.qty,l.fill1_qty+l.fill2_qty+l.fill3_qty)
        np.testing.assert_allclose(total*fee,l.commission+l.spread+l.slippage,atol=1e-8)
        np.testing.assert_allclose(l.net,l.gross-total*fee,atol=1e-8)
    err=np.max(np.abs(b.cash+b.reserved-1000-flow.cumsum()))
    require(err<1e-6,'daily reconciliation')
    return err

def run(scope,verify=False):
    t=time.monotonic()
    sig=frozen(scope)
    root=ROOT/scope;r=REPORT/scope
    if scope=='full':require(load(ROOT/'pilot/replayed.json')['ok'],'pilot')
    tasks=list(schedule(scope))
    f={}
    for key in ENTRIES:
        g=pd.read_parquet(ROOT/'frozen'/(key+'.parquet'))
        if scope=='pilot':g=g[g.asset==0]
        f[key]=np.ascontiguousarray(g.assign(side=1)[['signal','asset','side','risk','fold','score']].to_numpy(float))
        require(len(g)>0 and g.signal.min()>=FIRST and g.signal.max()<N,'clock')
    checks=[]
    for i,(e,name,c,mode,cap) in enumerate(tasks,1):
        d=folder(scope,e,name,c)
        ev=f[e]
        a=np.array(list(asdict(c).values()),float)
        args=(mode,float(cap),BUFFER,MIN_ATR,MAX_ATR)
        if not valid(d,sig):
            require(not verify,'missing run')
            trades,daily,codes=simulate(tape(),ev,filters(),a,FIRST,N,*args)
            l=pd.DataFrame(trades,columns=COLUMNS)
            b=pd.DataFrame(daily,columns=DAILY)
            status=pd.DataFrame({'portfolio':codes})
            if c.latency==1 and c.costs==1:
                independent,ic=matched(tape(),ev,filters(),a,FIRST,N,*args)
                pq=pd.DataFrame(independent,columns=COLUMNS)
                status['independent']=ic
                require(len(pq)==(ic==0).sum(),'matched')
                parquet(pq,d/'matched.parquet')
            require(len(l)==(codes==0).sum(),'decisions')
            reconcile(l,b,c)
            for file,frame in [('ledger',l),('daily',b),('decisions',status)]:parquet(frame,d/(file+'.parquet'))
            save(d/'complete.json',dict(signature=sig,hashes={p.name:sha(p) for p in d.glob('*.parquet')}))
        else:
            l,b,status=[pd.read_parquet(d/(p+'.parquet')) for p in ['ledger','daily','decisions']]
            require(len(status)==len(ev) and (status.portfolio==0).sum()==len(l),'coverage')
            reconcile(l,b,c)
        if i<=4:
            if scope=='full':
                ref,days,rejected=verified_v2(*ENTRIES[e])
                refdays=days.iloc[FIRST//1440:].reset_index(drop=True)
                np.testing.assert_allclose(status.portfolio[status.portfolio>0],rejected.code)
            else:
                from backtesting.execution import simulate as original,LEDGER
                x,y,z=original(tape(),ev,filters(),a,FIRST,N)
                ref=pd.DataFrame(x,columns=LEDGER);refdays=pd.DataFrame(y,columns=DAILY)
                np.testing.assert_array_equal(z,status.portfolio)
            np.testing.assert_allclose(ref.to_numpy(),l[ref.columns].to_numpy(),atol=1e-7,rtol=1e-10)
            diff=(refdays.equity-b.equity).abs().max()
            require(diff<1e-6,'baseline')
            checks.append(dict(entry=e,signals=len(ev),trades=len(l),rejected=len(ev)-len(l),reference=refdays.equity.iloc[-1],final=b.equity.iloc[-1],max_error=diff))
            if i==4 and not verify:csv(pd.DataFrame(checks),r/'baseline_reproduction.csv')
        if i%4==0:progress(i,len(tasks),t)
    if not verify:save(root/'replayed.json',dict(ok=True,count=len(tasks),signature=sig,seconds=time.monotonic()-t,peak_mib=psutil.Process().memory_info().peak_wset/2**20))
    print('Verified replay',scope,len(tasks),flush=True)
if __name__=='__main__':run(sys.argv[1],'--verify' in sys.argv)

