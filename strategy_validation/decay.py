"""Observed decision clocks and outcome diagnostics, separated from policy construction."""
from .common import *
from .extract import drift
from scipy.stats import rankdata

def corr(a,b,rank=True):
    a=np.asarray(a);b=np.asarray(b)
    ok=np.isfinite(a)&np.isfinite(b)
    if ok.sum()<3:return np.nan
    x=a[ok];y=b[ok]
    if np.ptp(x)==0 or np.ptp(y)==0:return np.nan
    if rank:x,y=rankdata(x),rankdata(y)
    return np.corrcoef(x,y)[0,1]

def ranking(f,k,stage,period):
    actual=stage=='executed'
    realized=f.realized_r if actual else f.net_r_multiple
    ret=f.actual_return if actual else f.net_return
    er=f.logistic_expected_net_r
    en=f.logistic_expected_net_return
    row=dict(plan=k,stage=stage,period=period,rows=len(f),resolved=ret.count(),expected_r_sd=er.std(),
             mean_r=realized.mean(),net=ret.mean(),expected=en.mean())
    for name,rank in [('pearson',False),('spearman',True)]:
        row[name+'_r']=corr(er,realized,rank)
        row[name+'_return']=corr(en,ret,rank)
    return row

def history_gaps(t,left,right):
    return float(np.diff(np.r_[left,np.sort(t),right]).max()/DAY)

def threshold(k,cp):
    return cp['cuts']['logistic'][3] if k=='A' else PLANS[k][2]

def decision(root,k):
    v,m,_=PLANS[k]
    f=pd.read_parquet(sorted((root/'predictions'/('A' if k=='B' else k)).glob('*.parquet')))
    f=f.sort_values(['decision_time','asset']).reset_index(drop=True)
    require(f.decision_time.between(START,LOCK-1).all() and not f.duplicated(['decision_time','asset']).any(),'clock')
    f['threshold']=f.top1 if k=='A' else PLANS[k][2]
    f['eligible']=f.valid_features&f.data_quality_valid&f.logistic_expected_net_r.notna()
    f['passed']=f.eligible & ((f.logistic_expected_net_r>=f.threshold) if k=='A' else (f.logistic_expected_net_r>f.threshold))
    f['signal']=(f.decision_time-START)//M
    keys=['signal','asset']
    r=pd.read_parquet(root/'runs'/k/'rejected.parquet')
    l=pd.read_parquet(root/'runs'/k/'ledger.parquet')
    l['realized_r']=l.net/l.initial_risk
    l['actual_return']=l.net/(l.qty*l.entry_price)
    f=f.merge(r[keys+['code']],on=keys,how='left',validate='1:1')
    f=f.merge(l[keys+['entry','actual_return','realized_r','net']],on=keys,how='left',validate='1:1')
    f['executed']=f.entry.notna()
    f['rejected']=f.code.notna()
    require(np.array_equal(f.passed.astype(int),f.executed.astype(int)+f.rejected.astype(int))
            and f.executed.sum()==len(l) and f.rejected.sum()==len(r),'order mismatch')
    f['month']=pd.to_datetime(f.decision_time,unit='ms',utc=True).dt.strftime('%Y-%m')
    f['symbol']=f.asset.map(dict(enumerate(SPOT+FUT)))
    f['decile']=0
    for name,ix in f.groupby('fold').indices.items():
        cp=load(CAL/v/m/(name+'.json'))
        f.loc[ix,'decile']=1+np.searchsorted(cp['cuts']['logistic'][5:],f.logistic_expected_net_r.to_numpy()[ix],side='right')
    f['trend']=0;f['liquid']=False;f['high_vol']=False;f['known']=False
    for asset,ix in f.groupby('asset').indices.items():
        z=tape_list()[int(asset)]
        h=f.signal.to_numpy()[ix]
        ix=ix[h>1440];h=h[h>1440]
        old=z[h-1441,3]
        ok=(old>0)&(z[h-1,3]>0)
        ret=z[h-1,3]/np.where(ok,old,1)-1
        # Closed preceding minute versus median of previous 96 quarter-hour observations.
        vol=pd.Series(z[14::15,4])
        med=vol.rolling(96,min_periods=96).median().shift().to_numpy()[h//15-1]
        trend,high,liquid=regime(ret,f.risk.to_numpy()[ix],z[h-1,4]>=med)
        for col,val in zip(['trend','high_vol','liquid','known'],[trend,high,liquid,ok&np.isfinite(med)]):
            f.loc[ix,col]=val
    return f

def decay(scope):
    t=time.monotonic()
    root,report,sig=init(scope)
    require(load(root/'verified.json')['ok'],'verify portfolios')
    rows=[];dist=[];ranks=[];bucket=[];reg=[];reject=[];drifts=[];funnel=[];audit=[];timeline=[]
    for i,k in enumerate(STRATS):
        f=decision(root,k)
        v,m,_=PLANS[k]
        market=v.split('_')[0]
        cols=['raw_p_tp','raw_p_sl','raw_p_timeout','logistic_p_tp','logistic_p_sl','logistic_p_timeout',
              'logistic_prediction_entropy','risk','volatility','raw_expected_net_r','logistic_expected_gross_return',
              'logistic_expected_net_return','logistic_expected_net_r','missing_fraction']
        f['cost_r']=(f.logistic_expected_gross_return-f.logistic_expected_net_return)/f.risk
        cols.append('cost_r')
        for name,g in f.groupby('fold'):
            start=pd.Timestamp(name+'-01',tz='UTC').value//10**6
            earlier=f[(f.decision_time<start)&(f.decision_time>=start-180*DAY)]
            require(g.fit_end.max()<start and g.decision_time.min()>=start and
                    g.decision_time.max()<(pd.Timestamp(name+'-01',tz='UTC')+pd.DateOffset(months=6)).value//10**6,'mapping')
            audit.append(dict(plan=k,fold=name,start=start,train_end=g.fit_end.max(),last=g.decision_time.max(),
                              rows=len(g),duplicates=g.duplicated(['asset','decision_time']).sum(),
                              resolved=g.label_end_time.notna().sum(),score_error_limit=2e-6))
            if len(earlier):
                for col in cols:
                    drifts.append(dict(plan=k,fold=name,metric=col,**drift(earlier[col].to_numpy(),g[col].to_numpy())))
        d=f.decision_time
        for sym,g in [('ALL',f),*list(f.groupby('symbol'))]:
            last_time=None
            for month,x in g.groupby('month'):
                lo=pd.Timestamp(month+'-01',tz='UTC')
                hi=(lo+pd.DateOffset(months=1)).value//10**6
                lo=lo.value//10**6
                info=dict(plan=k,month=month,year=month[:4],symbol=sym,market=market,fold=x.fold.iloc[0])
                selected=x[x.passed]
                executed=x[x.executed]
                if len(selected):last_time=selected.decision_time.max()
                n=len(x)
                score=x.logistic_expected_net_r
                scheduled=0
                for asset,block in x.groupby('asset'):
                    left=max(lo,g.loc[g.asset==asset,'decision_time'].iloc[0])
                    scheduled+=(hi-left)//900000
                rec=dict(info,opportunities=n,nominal_slots=scheduled,clock_gaps=scheduled-n,
                     predictions=score.count(),missing=n-score.count(),valid_features=x.valid_features.sum(),
                     incomplete_features=(x.missing_fraction>0).sum(),invalid_features=(~x.valid_features).sum(),
                     valid_atr=x.data_quality_valid.sum(),eligible=x.eligible.sum(),passed=len(selected),
                     rejected=x.rejected.sum(),executed=len(executed),threshold=x.threshold.iloc[0],
                     coverage=len(selected)/n,conversion=len(executed)/len(selected) if len(selected) else np.nan,
                     days_since_signal=(hi-last_time)/DAY if last_time else np.nan,
                     longest_idle_days=history_gaps(executed.decision_time,lo,hi),
                     no_cost_pass=((x.logistic_expected_gross_return/x.risk>x.threshold)&x.eligible).sum(),
                     nearest_threshold=(score-x.threshold).abs().min(),ev_max=score.max(),ev_sd=score.std(),
                     realized_net=executed.net.sum(),**x[cols].mean().to_dict())
                rows.append(rec)
                counts=x.code.value_counts()
                reject.append(dict(info,**{reason:counts.get(j,0) for j,reason in enumerate(REASONS) if j}))
                dist.append(dict(info,**{'q'+str(p):score.quantile(p/100) for p in [1,5,25,50,75,90,95,99,99.5,100]}))
        for period,x in [('all',f),*list(f.groupby('fold'))]:
            for stage,z in [('all',x),('eligible',x[x.eligible]),('filtered',x[x.passed]),
                            ('approved',x[x.executed]),('executed',x[x.executed])]:
                a=ranking(z,k,stage,period)
                bins=[]
                for dec,g in z[z.eligible].groupby('decile'):
                    y=g.net_r_multiple if stage!='executed' else g.realized_r
                    realized=g.net_return if stage!='executed' else g.actual_return
                    known=g.y.notna()
                    bins.append((dec,y.mean()))
                    bucket.append(dict(plan=k,stage=stage,period=period,decile=dec,n=len(g),resolved=y.count(),
                        r=y.mean(),net=realized.mean(),expected_r=g.logistic_expected_net_r.mean(),
                        tp=g.logistic_p_tp[known].mean(),observed_tp=g.y[known].eq(0).mean()))
                a['monotonicity']=corr(*zip(*bins)) if len(bins)>2 else np.nan
                a['spread']=dict(bins).get(10,np.nan)-dict(bins).get(1,np.nan)
                ranks.append(a)
        for axis in ['trend','high_vol','liquid']:
            known=f[f.known]
            change=known.groupby('asset')[axis].shift().ne(known[axis])
            for state,x in known.groupby(axis):
                s=x[x.executed].sort_values('entry')
                pnl=s.net.to_numpy()
                path_pnl=np.r_[0,pnl.cumsum()]
                reg.append(dict(plan=k,axis=axis,state=state,opportunities=len(x),passed=x.passed.sum(),
                          transitions=change.loc[x.index].sum(),trades=len(s),expectancy=s.net.mean(),
                          pnl=pnl.sum(),drawdown_usdt=(np.maximum.accumulate(path_pnl)-path_pnl).max()))
        for month,g in f[f.known].groupby('month'):
            timeline.append(dict(plan=k,month=month,bull=g.trend.eq(1).mean(),bear=g.trend.eq(-1).mean(),
                                 high_vol=g.high_vol.mean(),high_liquidity=g.liquid.mean()))
        progress(i+1,4,t)
        del f
    monthly=pd.DataFrame(rows)
    allsym=monthly[monthly.symbol=='ALL']
    for kind,keys in [('year',['plan','year']),('fold',['plan','fold']),('symbol',['plan','symbol']),('market',['plan','market'])]:
        z=monthly[monthly.symbol!='ALL'] if kind=='symbol' else allsym
        g=z.groupby(keys,as_index=False)['opportunities predictions missing valid_features invalid_features valid_atr eligible passed rejected executed no_cost_pass'.split()].sum()
        funnel.append(g.assign(level=kind,conversion=g.executed/g.passed.replace(0,np.nan)))
    for name,x in dict(signal_funnel=pd.concat(funnel),signal_decay=allsym,monthly_signal_coverage=monthly,
                        signal_rejection_reasons=reject,ev_distribution=dist,prediction_drift=drifts,
                        ev_ranking_validation=ranks,calibration_by_ev=bucket,market_regime_performance=reg,
                        regime_timeline=timeline,validation_leakage_audit=audit).items():
        csv(pd.DataFrame(x),report/(name+'.csv'))
    finish(root,'decay',t)
if __name__=='__main__':launch(decay)

