from .config import *
def choose(hist,i):
    if i<2:return 'cash',0.,0
    options=[]
    for p in sorted(POL):
        a=hist[p][:i]
        if min(sum(row[k] for row in a) for k in [0,1])<40:continue
        if min(sum(row[k] for row in a) for k in [2,3])<=0:continue
        v=np.array([row[2]/max(1,row[0]) for row in a])
        stress=[row[3]/max(1,row[1]) for row in a]
        score=np.median(v)-.5*np.std(v)-max(row[4] for row in a)+.5*np.median(stress)
        if score>0:options.append((p,float(score),sum(row[0] for row in a)))
    return max(options,key=lambda x:x[1],default=('cash',0.,0))
def history(scope,e):
    h={}
    for p in POL:
        l,b,_=read(path(scope,e,p))
        u,_,_=read(path(scope,e,p,2.))
        h[p]=[]
        for left,end in zip(EDGES,EDGES[1:]):
            right=end-DAY
            def prior(a):return a[(START+a.signal*M>=left)&(START+(a.exit+1)*M<=right)]
            x,y=prior(l),prior(u)
            eq=b.equity.to_numpy()
            r=eq/np.r_[1000,eq[:-1]]-1
            z=np.r_[1,np.cumprod(1+r[(DAYS>=left)&(DAYS<right)])]
            h[p].append((len(x),len(y),(x.net/x.initial_risk).sum(),(y.net/y.initial_risk).sum(),(1-z/np.maximum.accumulate(z)).max()))
    return h
def auxiliary(scope,e,f,sig,verify=False):
    h=history(scope,e)
    seq=[];parts=[]
    for i,(a,b) in enumerate(zip(EDGES,EDGES[1:])):
        p,score,n=choose(h,i)
        seq.append(dict(entry=e,fold=i,start=int(a),end=int(b),history_before=int(a-DAY),choice=p,score=score,n=n))
        if p!='cash':parts.append(events(f[(f.decision_time>=a)&(f.decision_time<b)],p))
    ev=np.vstack(parts) if parts else np.empty((0,10))
    execute(scope,e,'walk',ev,sig,verify=verify)
    for p in ['P00','P15']:
        l,_,_=read(path(scope,e,p))
        t=pd.to_datetime(START+l.signal*M,unit='ms')
        best=l.groupby('asset').net.sum().idxmax()
        month=l.groupby(t.dt.strftime('%Y-%m')).net.sum().idxmax()
        fold=l.groupby(np.searchsorted(EDGES,START+l.signal*M,side='right')-1).net.sum().idxmax()
        wins=l[l.net>0]
        ix=wins.nlargest(int(np.ceil(.05*len(wins))),'net').entry_row.to_numpy(int)
        masks=dict(best_symbol=f.asset!=best,memes=~f.asset.isin([2,3]),majors=f.asset.isin([0,1]),
            best_month=pd.to_datetime(f.decision_time,unit='ms').dt.strftime('%Y-%m')!=month,
            best_fold=(f.decision_time<EDGES[fold])|(f.decision_time>=EDGES[fold+1]),winners=~f.index.isin(ix),
            high=f.risk>=.01,low=f.risk<.01)
        for tag,mask in masks.items():
            execute(scope,e,p+'_'+tag,events(f[mask],p),sig,verify=verify)
    return seq

