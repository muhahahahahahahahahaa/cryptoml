"""Immutable factorial protocol. Only V1 decision streams and locked minute arrays are inputs."""
from research.exits.config import *
from research.exits.replay import tape, frozen, reconcile, valid
from backtesting.execution import DAILY
from .kernel import simulate,matched,COLUMNS
from dataclasses import replace
import hashlib,itertools
V1=ROOT
ROOT=OUT.parent/'exit_research_v2'
REPORT=Path('reports/exit_research_v2')
POL={f'P{i:02}':dict(sl=2. if i&8 else 1.5,tp=3 if i&4 else 2,hold=360 if i&2 else 240,cap=.15 if i&1 else 0.) for i in range(16)}
REF=dict(P00='base',P08='sl2',P04='tp3',P02='hold360',P01='cost0.15')
GRID=list(itertools.product([1.,1.5,2.],[1,2,5]))
EDGES=np.array([pd.Timestamp(a,tz='UTC').value//10**6 for a in ['2022-06','2022-12','2023-06','2023-12','2024-06','2024-12','2025-06','2025-12']])
DAYS=np.arange(COMMON,LOCK,DAY)
CUTOFF=N-365
PARAM=dict(version='exit_research_v2',policies=POL,primary='P15 vs P00',entries=ENTRIES,controls=asdict(Risk()),
    date_edges=EDGES.tolist(),matched_last_signal=CUTOFF,grid=GRID,decision_cost_bps=12,
    selection='expanding minimum 2 completed folds, exclude last UTC day, minimum 40 closed trades in each cost run, positive pooled net per initial risk at 1x and 2x, median fold mean R at 1x minus .5 SD minus max daily DD + .5 median fold mean R at 2x, score >0 else cash, lowest ID tie, carry positions',
    inference='paired simple daily differences, synchronized circular bootstrap 10000 seed 9300, one-sided centered p, Bonferroni per block 4 primary and 56 exploratory, require both blocks, two-sided percentile CI; factorial daily effects with paired block intervals',
    concentration='P00 and P15 for every entry; exclusions by entry signal, best by attributed net, top 5% of winners; retrospective only')
def init(scope):
    require(scope in ['pilot','full'] and EDGES[-1]==LOCK and EDGES[0]==COMMON,'calendar')
    check=frozen('full')
    require(load(V1/'full/replayed.json')['signature']==check,'V1 drift')
    manifest=json.loads(json.dumps(dict(**PARAM,v1=check,streams=load(V1/'audit.json')['files'],
        code={n:sha(Path(__file__).with_name(n+'.py')) for n in ['config','kernel','run','selection']})))
    for p in [ROOT/'experiment_manifest.json',REPORT/scope/'experiment_manifest.json']:
        if not p.exists():save(p,manifest)
        require(load(p)==manifest,'protocol drift')
    return fingerprint([manifest,scope])
def stream(scope,e):
    f=pd.read_parquet(V1/'frozen'/(e+'.parquet'),columns='decision_time asset risk fold score signal'.split())
    if scope=='pilot':f=f[f.asset==0]
    require(f.decision_time.min()>=COMMON and f.decision_time.max()<LOCK and
            (f.signal*M+START==f.decision_time).all() and f.signal.is_monotonic_increasing,'clock')
    return f.reset_index(drop=True)
def events(f,p):
    a=POL[p]
    return np.ascontiguousarray(f.assign(side=1,factor=a['sl']/1.5,target=a['tp'],hold=a['hold'],cap=a['cap'])[
        'signal asset side risk fold score factor target hold cap'.split()].to_numpy(float))
def path(scope,e,p,cost=1.,lat=1):
    return ROOT/scope/'runs'/f'{e}_{p}_{cost:g}_{lat}'
def read(d):
    return [pd.read_parquet(d/(k+'.parquet')) for k in ['ledger','daily','decisions']]
def execute(scope,e,p,ev,sig,cost=1.,lat=1,verify=False):
    d=path(scope,e,p,cost,lat)
    token=fingerprint([sig,d.name,hashlib.sha256(ev.tobytes()).hexdigest()])
    c=Risk(costs=cost,latency=lat)
    if valid(d,token):
        l,b,z=read(d)
    else:
        require(not verify,'missing '+d.name)
        a=np.array(list(asdict(c).values()),float)
        trades,daily,codes=simulate(tape(),ev,filters(),a,FIRST,N)
        l=pd.DataFrame(trades,columns=COLUMNS)
        b=pd.DataFrame(daily,columns=DAILY+['risk_minutes','loss_minutes','halt_minutes'])
        z=pd.DataFrame(dict(code=codes,signal=ev[:,0],asset=ev[:,1],sl=1.5*ev[:,6],tp=ev[:,7],hold=ev[:,8],cap=ev[:,9],
            score=ev[:,5],cost_r=.0012/(ev[:,3]*ev[:,6]),cost_bps=12.))
        if p in POL and cost==lat==1:
            mask=ev[:,0]<=CUTOFF
            independent,ic=matched(tape(),ev[mask],filters(),a,FIRST,N)
            z['independent']=17
            z.loc[mask,'independent']=ic
            parquet(pd.DataFrame(independent,columns=COLUMNS),d/'matched.parquet')
        reconcile(l,b,c)
        for key,frame in [('ledger',l),('daily',b),('decisions',z)]:parquet(frame,d/(key+'.parquet'))
        save(d/'complete.json',dict(signature=token,hashes={p.name:sha(p) for p in d.glob('*.parquet')}))
    require(len(l)==(z.code==0).sum() and len(z)==len(ev) and len(b)==len(DAYS),'coverage')
    np.testing.assert_array_equal(z.score,ev[:,5])
    if len(l):
        np.testing.assert_array_equal(l.signal+lat,l.entry)
        np.testing.assert_array_equal(l.ev_r,ev[l.entry_row.to_numpy(int),5])
        require((l.exit<N).all(),'end')
    err=reconcile(l,b,c)
    return l,b,z,err

