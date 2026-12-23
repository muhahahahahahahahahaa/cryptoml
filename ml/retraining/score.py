"""Earlier OOF forecasts only. Keep outcome eligibility out of signal construction."""
from .train import *
from ml.calibration.core import METHODS,fit,execution,forecast,costs,thresholds
from ml.calibration.engine import targets,joined,prediction
from ml.calibration.metrics import discrimination,reliability
from scipy.special import xlogy
from scipy.stats import rankdata
from backtesting.config import CAL

def archive(f):
    ok=f.risk.between(.0001,.5,inclusive='left')
    a=f[ok]
    return a.iloc[np.linspace(0,len(a)-1,min(4096,len(a)),dtype=int)][['decision_time','label_end_time','risk','gross_return','net_return','y',*PROBS]].copy()
def past(hist,start):
    h=pd.concat(hist,ignore_index=True)
    require(h.label_end_time.max()<start and h.decision_time.max()<start,'OOF leakage')
    return h
def direct(x,k,risk):
    if k=='R24':return x,x*risk
    return x/risk,x
def loss(p,y):
    return -np.log(np.maximum(p[np.arange(len(y)),y],1e-15))
def prepare(scope,k):
    root=ROOT/scope
    history=[]
    losses=dict.fromkeys(METHODS,0.)
    if k=='M0':
        tar=targets('spot_long',False)
        for fold in calendar('spot'):
            if fold[0]>='2020-12':break
            old=joined(prediction('primary','spot_long','catboost',fold,False)[0],tar)
            history.append(archive(old))
            if len(history)>1:
                j=load(CAL/'spot_long/catboost'/(fold[0]+'.json'))
                for m in METHODS:losses[m]+=j['losses'][m]
        del tar
    for model,fold in jobs(scope):
        if model!=k:continue
        name,left,start,end=fold
        d=root/k/name
        j=load(d/'manifest.json')
        f=pd.read_parquet(d/'predictions.parquet')
        good=f.resolved.to_numpy(bool)
        risk=f.risk.to_numpy(float)
        safe=np.where(f.valid,risk,.01)
        info=dict(fold=name,start=start,end=end,model=k)
        base=f[['decision_time','asset','fold','risk','valid','resolved','missing','atr4','vol','net_r_multiple','net_return','y']].copy()
        if k in ('R24','N24'):
            for mode,x in [('direct',f.direct.to_numpy()),('mean',np.full(len(f),j['mean_r' if k=='R24' else 'mean_net'])),
                           ('cost',-sum(costs(np.zeros(len(f)),1)))]:
                r,net=direct(x,'N24' if mode=='cost' else k,safe)
                yield info,mode,base.assign(score=r,net=net,cut=np.nan)
            continue
        if history:
            h=past(history,start)
            winner=min(losses,key=losses.get)
            p=h[PROBS].to_numpy()
            pay,_=execution(h,safe,1,True)
            prior,_=execution(h,h.risk.to_numpy(),1,True)
            for method,func in zip(METHODS,fit(p,h.y.to_numpy(int))):
                q=func(f[PROBS].to_numpy())
                old=func(p)
                out=forecast(q,pay,0,safe,1)
                z=forecast(old,prior,0,h.risk.to_numpy(),1)
                cut=thresholds(z['expected_net_r'],old[:,0])[3]
                ix=good & f.original_oof.to_numpy() if k=='M0' else good
                losses[method]+=float(loss(q[ix],f.y.to_numpy()[ix]).mean())
                if method in ('raw','logistic',winner):
                    b=base.assign(score=out['expected_net_r'],net=out['expected_net_return'],cut=cut)
                    b[PROBS]=q
                    details=dict(**info,calibration_end=int(h.label_end_time.max()),choice=winner)
                    if method in ('raw','logistic'):yield details,method,b
                    if method==winner:yield details,'prior',b
        else:
            yield info,'warmup',base
        history.append(archive(f[good & f.original_oof.to_numpy()] if k=='M0' else f[good]))

def corr(x,y):
    return np.corrcoef(x,y)[0,1] if np.ptp(x)>0 and np.ptp(y)>0 else np.nan

def evaluate(frame,info,curves,bins,daily,drift):
    a=frame[frame.resolved&frame.valid&frame.net_r_multiple.notna()&frame.net_return.notna()]
    require(len(a)>0 and a.y.isin([0,1,2]).all(),'evaluation')
    row=dict(**info,n=len(a),coverage=len(a)/len(frame))
    if 'p_tp' in a:
        q=a[PROBS].to_numpy()
        y=a.y.to_numpy(int)
        validate(q)
        ll=loss(q,y)
        row.update(log_loss=ll.mean(),brier=np.square(q-np.eye(3)[y]).sum(1).mean(),entropy=-xlogy(q,q).sum(1).mean())
        for i,c in enumerate(['tp','sl','timeout']):
            row[c+'_auc'],row[c+'_ap']=discrimination(q[:,i],y==i)
            e,_,tab=reliability(q[:,i],y==i)
            row[c+'_ece']=e
            curves.extend(dict(**info,label=c,**t) for t in tab)
        if info['method']=='logistic':
            daily.append(pd.DataFrame(dict(day=a.decision_time.to_numpy()//DAY,ll=ll)).groupby('day').ll.mean().reset_index().assign(model=info['model']))
        for missing,g in a.groupby(pd.cut(a.missing,[-1,0,.05,.1,1]),observed=True):
            drift.append(dict(**info,missing_band=str(missing),n=len(g),tp=g.p_tp.mean(),ev=g.score.mean(),
                          realized=g.net_r_multiple.mean(),log_loss=loss(g[PROBS].to_numpy(),g.y.to_numpy(int)).mean()))
    for unit,col,actual in [('r','score','net_r_multiple'),('net','net','net_return')]:
        x=a[col].to_numpy(float);y=a[actual].to_numpy(float)
        error=x-y
        ix=np.array_split(np.argsort(x,kind='stable'),10)
        means=[]
        for n,g in enumerate(ix):
            means.append(y[g].mean())
            bins.append(dict(**info,unit=unit,decile=n+1,n=len(g),expected=x[g].mean(),actual=means[-1],bias=error[g].mean()))
        stats=dict(mean=x.mean(),sd=x.std(),q05=np.quantile(x,.05),q95=np.quantile(x,.95),actual=y.mean(),
            spearman=corr(rankdata(x),rankdata(y)),pearson=corr(x,y),mae=np.abs(error).mean(),
            rmse=np.sqrt((error**2).mean()),median_error=np.median(np.abs(error)),tail=means[-1] if np.ptp(x) else np.nan,
            spread=means[-1]-means[0] if np.ptp(x) else np.nan,monotonicity=np.mean(np.diff(means)>=0) if np.ptp(x) else np.nan)
        row.update({unit+'_'+k:v for k,v in stats.items()})
    return row

def score(scope):
    root=ROOT/scope;r=REPORT/scope
    rows=[];metrics=[];curves=[];bins=[];daily=[];drift=[];features=[];clocks={};prev={}
    from strategy_validation.extract import drift as divergence
    models=list(dict.fromkeys(k for k,f in jobs(scope)))
    for k in models:
        print('forecast',k,flush=True)
        for info,mode,b in prepare(scope,k):
            name=info['fold']
            d=root/k/name
            ids=pd.util.hash_pandas_object(b[['decision_time','asset','resolved','valid','y']],index=False).to_numpy()
            require(np.array_equal(ids,clocks.setdefault(name,ids)),'population')
            detail=dict(**info,method=mode)
            rows.append(dict(**detail,clock=len(b),resolved=int(b.resolved.sum()),valid=int(b.valid.sum()),unresolved=int((~b.resolved).sum())))
            if mode=='warmup':continue
            pq(b,root/'scores'/k/mode/(name+'.parquet'))
            metrics.append(evaluate(b,detail,curves,bins,daily,drift))
            if mode in ['logistic','direct']:
                z=pd.read_parquet(d/'features.parquet')
                now=set(z.feature)
                old=prev.get(k,(now,None))
                z['jaccard']=len(now&old[0])/len(now|old[0])
                z['model']=k;z['fold']=name
                features.append(z)
                cols=['risk','atr4','vol','missing','score','net']+(['p_tp','p_sl','p_timeout'] if mode=='logistic' else [])
                if old[1] is not None:
                    for col in cols:
                        drift.append(dict(**detail,variable=col,**divergence(old[1][col].to_numpy(float),b[col].to_numpy(float))))
                prev[k]=(now,b[cols].copy())
        prev.clear()
    m=pd.DataFrame(metrics)
    for file,frame in [('signal_coverage',pd.DataFrame(rows)),('fold_metrics',m),('calibration_curves',pd.DataFrame(curves)),
        ('ev_deciles',pd.DataFrame(bins)),('feature_stability',pd.concat(features)),('prediction_drift',pd.DataFrame(drift)),
        ('regression_metrics',m[m.method.isin(['cost','direct','mean'])]),('calibration_comparison',m[m.log_loss.notna()])]:
        csv(frame,r/(file+'.csv'))
    pq(pd.concat(daily),root/'loss.parquet')
    if scope=='full':
        common=m[m.start>=COMMON].copy()
        ref=common[common.model=='M0'].set_index(['fold','method']).log_loss
        common['delta_loss']=common.log_loss-[ref.get((a.fold,a.method),np.nan) for a in common.itertuples()]
        csv(common,r/'training_window_comparison.csv')
        board=common.groupby(['model','method']).agg(folds=('fold','size'),loss=('log_loss','mean'),sd=('log_loss','std'),
            delta=('delta_loss','mean'),brier=('brier','mean'),tp_auc=('tp_auc','mean'),sl_auc=('sl_auc','mean'),
            r_mae=('r_mae','mean'),r_rank=('r_spearman','mean'),net_mae=('net_mae','mean'),net_rank=('net_spearman','mean')).reset_index()
        csv(board,r/'model_leaderboard.csv')
        csv(board[board.method.isin(['direct','mean','cost','logistic'])],r/'cost_aware_comparison.csv')

