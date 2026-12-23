"""Predeclared stress tests, causal thresholds and out-of-fold portfolio selection."""
from .common import *
from dataclasses import replace
from backtesting.config import SENS
from backtesting.engine import orders

def cutoffs(times,score,window,levels,minimum=500,group=None):
    require(np.all(np.diff(times)>=0) and np.isfinite(score).all(),'unsorted or missing')
    group=np.zeros(len(times),int) if group is None else group
    days,ix=np.unique(times//DAY,return_index=True)
    out=np.full((len(times),len(levels)),np.nan)
    prev=np.searchsorted(times,(days-window)*DAY)
    for start,left,right in zip(prev,ix,np.r_[ix[1:],len(times)]):
        for k in np.unique(group[left:right]):
            history=score[start:left][group[start:left]==k]
            if len(history)>=minimum:
                out[left:right][group[left:right]==k]=np.quantile(history,1-np.array(levels)/100)
    return out

def events(f,mask,score='logistic'):
    x=f.loc[mask,['decision_time','asset','risk','fold',score]].copy()
    x.decision_time=(x.decision_time-START)//M
    x.insert(2,'side',1)
    a=x.to_numpy(float)
    return a[np.lexsort((a[:,1],-a[:,5],a[:,0]))]

def universe(scope,root):
    pilot=scope=='pilot'
    for k in ['A','B','C','D','cash','hold']:
        yield k,orders(k,'logistic',pilot),Risk()
    for key,change in SENS.items():
        if not key.startswith(('lev','maintenance')):
            yield 'B_'+key,orders('B','logistic',pilot),Risk(**change)
    for k in ['raw','prior']:
        yield 'B_'+k,orders('B',k,pilot),Risk()
    v,m,_=PLANS['B']
    f=pd.read_parquet(sorted((OUT/'scores'/v/m).glob('*.parquet')))
    if pilot:f=f[f.asset==0]
    f=f.sort_values(['decision_time','asset']).reset_index(drop=True)
    score=f.logistic.to_numpy()
    times=f.decision_time.to_numpy()
    require(times.max()<LOCK and not f.duplicated(['decision_time','asset']).any(),'clock')
    for k in FIXED:
        if k!=.1:yield f'fixed{k:g}',events(f,score>k),Risk()
    for w in WINDOW:
        cuts=cutoffs(times,score,w,PERCENT)
        for i,k in enumerate(PERCENT):
            yield f'p{k:g}_{w}',events(f,score>=cuts[:,i]),Risk()
        for tag,floor in [('positive',0.),('floor',PROTOCOL['hybrid_min'])]:
            yield tag+str(w),events(f,(score>=cuts[:,1])&(score>floor)),Risk()
        separate=cutoffs(times,score,w,[1],group=f.risk.to_numpy()>=.01)[:,0]
        yield 'vol'+str(w),events(f,score>=separate),Risk()
        days,idx=np.unique(times//DAY,return_index=True)
        tbl=pd.DataFrame(cuts[idx],columns=['top'+str(p) for p in PERCENT])
        tbl['utc_day']=days
        tbl['window']=w
        for high in [False,True]:
            temp=pd.DataFrame({'day':times//DAY,'x':separate})
            tab=temp[(f.risk.to_numpy()>=.01)==high].groupby('day').x.first()
            tbl['high' if high else 'low']=pd.Series(days).map(tab)
        parquet(tbl,root/('thresholds'+str(w)+'.parquet'))
    base=orders('B','logistic',pilot)
    for seed in range(10):
        z=base.copy()
        week=z[:,0].astype(int)//10080
        z[:,0]+=15*np.random.default_rng(9300+seed).integers(1,97,week.max()+1)[week]
        idx=pd.MultiIndex.from_arrays([z[:,0]*M+START,z[:,1]])
        a=f.set_index(['decision_time','asset'])[['risk','fold']].reindex(idx)
        z[:,3:5]=a.to_numpy()
        z[:,5]=0
        z=z[np.isfinite(z[:,3])]
        yield 'random'+str(seed),z[np.lexsort((z[:,1],z[:,0]))],Risk()

def execute(root,key,ev,c,stamp,verify=False):
    d=root/'runs'/key
    files=[d/(n+'.parquet') for n in ('ledger','daily','rejected')]
    cp=d/'complete.json'
    import hashlib
    sign=fingerprint([stamp,key,asdict(c),hashlib.sha256(ev.tobytes()).hexdigest()])
    first=clock() if key.startswith('D') else 0
    if cp.exists():
        j=load(cp)
        require(sign==j['signature'] and [sha(p) for p in files]==j['hashes'],'stale '+key)
        l,b,r=[pd.read_parquet(p) for p in files]
    else:
        require(not verify,'missing '+key)
        require(not len(ev) or (np.isfinite(ev).all() and np.all(np.diff(ev[:,0])>=0)
                and ev[:,0].min()>=first and ev[:,0].max()<N),'signal time')
        t,eq,codes=simulate(tape_list(),ev,filters(),np.array(list(asdict(c).values()),float),first,N,key=='hold')
        l,b=pd.DataFrame(t,columns=LEDGER),pd.DataFrame(eq,columns=DAILY)
        no=codes>0
        r=pd.DataFrame(ev[no,:3].astype(int),columns=['signal','asset','side'])
        r['code']=codes[no]
        reconcile(b,l,c,first)
        require(len(l)+len(r)==len(ev),'funnel')
        for p,f in zip(files,[l,b,r]):parquet(f,p)
        save(cp,dict(signature=sign,hashes=[sha(p) for p in files],decisions=len(ev)))
    err=reconcile(b,l,c,first)
    require(len(l)+len(r)==len(ev),'counts')
    return l,b,r,err

def days(name,b):
    first=clock() if name.startswith('D') else 0
    t=START+first*M+np.arange(len(b))*DAY
    return t,b.equity.to_numpy()/np.r_[1000,b.equity.to_numpy()[:-1]]-1

def edges():
    return [t.value//10**6 for t in pd.date_range('2020-06-01','2025-12-01',freq='6MS',tz='UTC')]

def choose(data,cut,rolling):
    boundaries=edges()
    pos=boundaries.index(cut)
    start=max(0,pos-3) if rolling else 0
    records=[]
    for k,(l,b) in data.items():
        t,ret=days(k,b)
        if not np.any(t<cut):continue
        sharpes=[];samples=[];pnls=[];draws=[]
        for left,right in zip(boundaries[start:pos],boundaries[start+1:pos+1]):
            if left<t[0]:continue
            a=ret[(t>=left)&(t<right-DAY)]
            if not len(a):continue
            sharpes.append(np.sqrt(365)*a.mean()/a.std() if a.std()>0 else 0.)
            eq=np.r_[1.,np.cumprod(1+a)]
            draws.append((1-eq/np.maximum.accumulate(eq)).max())
            tr=l[(l.entry*M+START>=left)&(l.exit*M+START<right-DAY)]
            samples.append(len(tr))
            pnls.append((tr.net-tr.commission-tr.spread-tr.slippage).sum())
        n=sum(samples)
        if len(sharpes)<2 or n<40 or sum(pnls)<=0:continue
        score=np.mean(sharpes)-.5*np.std(sharpes)-2*max(draws)-2*n/len(sharpes)/1000-1/np.sqrt(n)
        records.append((score,k,n,np.mean(sharpes),sum(pnls)))
    return max(records+[(0.,'cash',0,0.,0.)])

def run(scope,verify=False):
    begin=time.monotonic()
    root,report,stamp=init(scope)
    stamp=fingerprint([stamp,sha(Path(__file__))])
    if scope=='full':require(load(BASE/'pilot/verified.json')['ok'],'pilot required')
    logs=[];data={};pool={};choices=[]
    def go(key,ev,c=Risk()):
        l,b,r,error=execute(root,key,ev,c,stamp,verify)
        if key in STRATS and len(key)==1:
            ref=OUT/scope/(key+'_logistic_base')
            for name,table in [('trades',l),('equity',b),('rejects',r)]:
                pd.testing.assert_frame_equal(pd.read_parquet(ref/(name+'.parquet')),table,check_dtype=False,check_exact=True)
        logs.append(dict(name=key,signals=len(ev),executed=len(l),rejected=len(r),error=error,final=b.equity.iloc[-1]))
        if key in PROTOCOL['universe'] or key=='cash':
            data[key]=(l,b);pool[key]=ev
        progress(len(logs),84,begin)
        return l
    for key,ev,c in universe(scope,root):go(key,ev,c)
    for mode in ['rolling','expanding']:
        pieces=[]
        for left,right in zip(edges(),edges()[1:]):
            score,k,n,sh,stress=choose(data,left,mode=='rolling')
            x=pool[k]
            times=START+x[:,0]*M
            pieces.append(x[(times>=left)&(times<right)])
            choices.append(dict(mode=mode,start=left,end=right,chosen=k,n=n,score=score,prior_sharpe=sh,
                                stress=stress,history_exclusive=left-DAY))
        go(mode,np.vstack(pieces))
    for k in STRATS:
        e=pool[k];l=data[k][0]
        if l.empty:continue
        winner=l.groupby('asset').net.sum().idxmax()
        month=pd.to_datetime(START+l.entry*M,unit='ms',utc=True).dt.strftime('%Y-%m')
        best=l.groupby(month).net.sum().idxmax()
        t=pd.to_datetime(START+e[:,0]*M,unit='ms',utc=True)
        for label,mask in [('late',t.year>=2022),('symbol',e[:,1]!=winner),('month',t.strftime('%Y-%m')!=best),
                           ('memes',~np.isin(e[:,1]%7,[2,3])),('majors',e[:,1]%7<2)]:
            go(k+'_exclude_'+label,e[mask])
    csv(pd.DataFrame(choices),report/'walk_forward_selection.csv')
    csv(pd.DataFrame(logs),report/'reconciliation.csv')
    finish(root,'verification' if verify else 'simulation',begin,len(logs))
    if verify:save(root/'verified.json',dict(ok=True,source=stamp))

if __name__=='__main__':
    import sys
    verify='--verify' in sys.argv
    if verify:sys.argv.remove('--verify')
    launch(lambda scope:run(scope,verify))

