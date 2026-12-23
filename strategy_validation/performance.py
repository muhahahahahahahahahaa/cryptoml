"""Fold-purged selection diagnostics and development-only inference."""
from .sim import *
from scipy.stats import norm,skew,kurtosis
from backtesting.metrics import bootstrap
from .decay import history_gaps

def performance(ret):
    eq=np.r_[1.,np.cumprod(1+ret)]
    return dict(total_return=eq[-1]-1,max_dd=(1-eq/np.maximum.accumulate(eq)).max(),
                sharpe=ret.mean()/ret.std()*np.sqrt(365) if ret.std()>1e-12 else np.nan)

def recent_ranges():
    dates={'early':('2020-06','2022-01'),'2022':('2022-01','2023-01'),'2023':('2023-01','2024-01'),
           '2024':('2024-01','2025-01'),'2025':('2025-01','2025-12'),'last24':('2023-12','2025-12'),
           'last12':('2024-12','2025-12'),'last6':('2025-06','2025-12'),'post2021':('2022-01','2025-12')}
    return {k:tuple(pd.Timestamp(d+'-01',tz='UTC').value//10**6 for d in pair) for k,pair in dates.items()}

def chance(x,target):
    if len(x)<4 or x.std()<1e-12:return np.nan
    s=x.mean()/x.std()
    var=(1-skew(x)*s+(kurtosis(x,fisher=False)-1)*s*s/4)/(len(x)-1)
    return norm.cdf((s-target)/np.sqrt(max(1e-20,var)))

def adjusted(x,block,seed=9300):
    rng=np.random.default_rng(seed)
    n=len(x)
    cs=np.r_[0.,np.cumsum(np.r_[x,x[:block]])]
    length,tail=divmod(n,block)
    full=cs[block:block+n]-cs[:n]
    last=cs[tail:tail+n]-cs[:n]
    totals=[]
    for i in range(20):
        starts=rng.integers(n,size=(500,length+1))
        totals.extend((full[starts[:,:length]].sum(1)+last[starts[:,-1]])/n)
    a=np.array(totals)
    return [*np.percentile(a,[2.5,97.5]),(1+np.sum(a-x.mean()>=x.mean()))/(1+len(a))]

def frequency(s,t,left):
    days=(LOCK-left)/DAY
    months=pd.period_range(pd.Timestamp(left,unit='ms'),pd.Timestamp(LOCK-1,unit='ms'),freq='M')
    dates=pd.to_datetime(t,unit='ms')
    return dict(per_day=len(t)/days,per_week=7*len(t)/days,per_month=len(t)/len(months),
        active_days=len(dates.normalize().unique()),zero_months=len(months)-len(dates.to_period('M').unique()),
        median_signal_minutes=np.median(np.diff(np.sort(s)))/M if len(s)>1 else np.nan,
        max_signal_idle_days=history_gaps(s,left,LOCK),max_trade_idle_days=history_gaps(t,left,LOCK),
        last_trade=str(dates.max()) if len(t) else '',notifications_day=len(s)/days)

def report_all(scope):
    tick=time.monotonic()
    root,report,sig=init(scope)
    require(load(root/'verified.json')['ok'],'unverified')
    rec=pd.read_csv(report/'reconciliation.csv')
    board=[];recent=[];freq=[];daily=[];infer=[];roll=[];remove=[];limits=[]
    raw={}
    selection=pd.read_csv(report/'walk_forward_selection.csv')
    for j,row in rec.iterrows():
        k=row['name']
        folder=root/'runs'/k
        l,b,r=[pd.read_parquet(folder/(p+'.parquet')) for p in ('ledger','daily','rejected')]
        times,ret=days(k,b)
        raw[k]=ret
        signal=START+np.r_[l.signal,r.signal]*M
        entered=START+l.entry.to_numpy()*M
        monthly=pd.to_datetime(times,unit='ms').to_period('M')
        a=performance(ret)
        board.append(dict(name=k,signals=row.signals,trades=len(l),final=row.final,**a,
             minute_dd=b.peak_drawdown.max(),exposure=b.minutes.mean()/1440,profit_factor=l.net[l.net>0].sum()/max(1e-12,-l.net[l.net<0].sum()) if len(l) else np.nan,
             avg_net=l.net.mean(),cost=l.commission.sum()+l.spread.sum()+l.slippage.sum(),
             funding=l.funding.sum(),annual_turnover=365*len(l)/len(ret),worst_day=ret.min(),
             positive_months=(pd.Series(ret+1).groupby(monthly).prod()>1).mean(),unresolved=l.unresolved.sum()))
        freq.append(dict(name=k,**frequency(signal,entered,times[0]),hold_minutes=(l.exit-l.entry+1).mean(),
            exposure=b.minutes.mean()/1440,expiration_minutes=5 if k=='B_delay5' else 2 if k=='B_delay2' else 1))
        for period,(start,end) in recent_ranges().items():
            mask=(times>=start)&(times<end)
            if mask.any():
                recent.append(dict(name=k,period=period,days=mask.sum(),**performance(ret[mask]),
                    trades=((entered>=start)&(entered<end)).sum(),exposure=b.minutes[mask].mean()/1440))
        if k in ['A','B','C','D']:
            win=l[l.net>0]
            drop=win.nlargest(int(np.ceil(len(win)*.05)),'net')
            remove.append(dict(plan=k,dropped=len(drop),remaining_pnl=l.net.sum()-drop.net.sum(),original=l.net.sum()))
        if k=='B':
            worst=times[ret.argmin()]
            date=START+l.exit*M
            affected=l[(date>=worst)&(date<worst+DAY)]
            csv(affected,report/'worst_day_trades.csv')
            csv(pd.DataFrame([dict(day=pd.Timestamp(worst,unit='ms'),draw=ret.min(),halt=b.halt.iloc[ret.argmin()],
               prior=b.equity.iloc[ret.argmin()-1],closing=b.equity.iloc[ret.argmin()],
               closed_pnl=affected.net.sum(),active_at_midnight=(START+affected.entry*M<worst).sum())]),report/'worst_day.csv')
        if k in ('expanding','rolling'):
            for z in selection[selection['mode']==k].itertuples():
                ix=(times>=z.start)&(times<z.end)
                roll.append(dict(mode=k,chosen=z.chosen,start=z.start,prior_sharpe=z.prior_sharpe,
                      trades=((entered>=z.start)&(entered<z.end)).sum(),**performance(ret[ix])))
        daily.append(pd.DataFrame(dict(name=k,time=times,ret=ret,equity=b.equity)))
    out=pd.DataFrame(board)
    trials=len(out)
    scale=out.sharpe.std()/np.sqrt(365)
    hurdle=scale*(.422784*norm.ppf(1-1/trials)+.577216*norm.ppf(1-1/(trials*np.e)))
    for j,(k,x) in enumerate(raw.items()):
        for block in [7,28]:
            low,high,p=adjusted(x,block)
            infer.append(dict(name=k,trials=trials,draws=10000,block=block,psr=chance(x,0.),dsr=chance(x,hurdle),
                              hurdle_annual=hurdle*np.sqrt(365),mean_low=low,mean_high=high,p=p,adjusted=min(1.,p*trials*2)))
        if j%10==0:progress(j+1,trials,tick)
    parquet(pd.concat(daily,ignore_index=True),root/'daily.parquet')
    for label,data in dict(strategy_validation_leaderboard=out,overfitting_metrics=infer,
        strategy_b_stress_test=out[out.name.str.match('^B($|_(?!exclude))')],
        adaptive_threshold_comparison=out[out.name.str.match('^(B$|fixed|p[0-9]|vol|positive|floor)')],
        day_trading_suitability=freq,recent_performance=recent,selection_stability=roll,
        retrospective_winner_exclusion=remove).items():csv(pd.DataFrame(data),report/(label+'.csv'))
    finish(root,'performance',tick,trials)
if __name__=='__main__':launch(report_all)

