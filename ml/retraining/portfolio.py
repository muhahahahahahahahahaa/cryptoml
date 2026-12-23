"""Frozen policy replay. No label is passed to the execution engine."""
from .train import *
from .audit import attribution
from strategy_validation.sim import execute,cutoffs,events,days
from strategy_validation.performance import adjusted,frequency
from backtesting.config import Risk,START,M,OUT
from backtesting.execution import REASONS
from backtesting.engine import gate
from dataclasses import replace

def policies(f,k):
    s=f.logistic.to_numpy()
    t=f.decision_time.to_numpy()
    c=cutoffs(t,s,30,[.5,1])
    if k.startswith('M'):yield 'A',s>=f.cut.to_numpy()
    if k!='N24':
        yield 'B',s>.1
        yield 'fixed05',s>.05
    yield 'top05',s>=c[:,0]
    yield 'top1',s>=c[:,1]
    yield 'positive30',(s>=c[:,1])&(s>0)
    if k!='N24':
        yield 'floor90',(s>=cutoffs(t,s,90,[1])[:,0])&(s>.05)
    yield 'NO_TRADE',np.zeros(len(f),bool)
def windows(start):
    yield 'common',start,CFG.lock
    for year in range(2022,2026):
        a=max(start,ms(str(year)+'-01-01'))
        b=min(CFG.lock,ms(str(year+1)+'-01-01'))
        if b>a:yield str(year),a,b
    for n in [6,12,24]:
        a=ms(pd.Timestamp(CFG.lock,unit='ms')-pd.DateOffset(months=n))
        if a>=start:yield 'last'+str(n),a,CFG.lock
def summary(t,ret,l,b,ev,left,right):
    ix=(t>=left)&(t<right)
    x=ret[ix]
    entered=START+l.entry.to_numpy()*M
    trades=l[(entered>=left)&(entered<right)]
    entered=START+trades.entry.to_numpy()*M
    signals=START+ev[:,0]*M
    signals=signals[(signals>=left)&(signals<right)]
    eq=np.r_[1.,np.cumprod(1+x)]
    stamps=np.r_[left,np.sort(entered),right]
    dd=(1-eq/np.maximum.accumulate(eq)).max()
    down=np.mean(np.minimum(0,x)**2)**.5
    dates=pd.to_datetime(entered,unit='ms')
    months=len(pd.to_datetime(t[ix],unit='ms').to_period('M').unique())
    losses=-trades.net[trades.net<0].sum()
    return dict(total=eq[-1]-1,annual=eq[-1]**(365/len(x))-1,max_dd=dd,
        sharpe=x.mean()/x.std()*np.sqrt(365) if x.std()>0 else np.nan,
        sortino=x.mean()/down*np.sqrt(365) if down else np.nan,
        profit_factor=trades.net[trades.net>0].sum()/losses if losses else np.nan,
        realized_r=(trades.net/trades.initial_risk).mean(),cost=(trades.commission+trades.spread+trades.slippage).sum(),
        signals=len(signals),trades=len(trades),active_days=dates.normalize().nunique(),
        zero_months=months-dates.to_period('M').nunique(),max_idle_days=np.diff(stamps).max()/DAY,
        exposure=b.minutes.to_numpy()[ix].mean()/1440,holding_minutes=(trades.exit-trades.entry+1).mean(),
        final=b.equity.to_numpy()[ix][-1])
def replay(scope,verify=False):
    root=ROOT/scope;r=REPORT/scope
    start=COMMON if scope=='full' else ms('2021-06-01')
    stop=CFG.lock if scope=='full' else ms('2021-12-01')
    stamp=gate()
    require(stamp==load(OUT/'full/verified.json')['signature'],'engine')
    stamp=fingerprint([stamp,sha(Path(__file__)),load(root/'trained.json')['signature'],sha(Path('strategy_validation/sim.py'))])
    board=[];recent=[];monthly=[];regimes=[];reject=[];paths=[];folds=[]
    for k in (MODELS if scope=='full' else ['M2']):
        mode='logistic' if k.startswith('M') else 'direct'
        files=sorted((root/'scores'/k/mode).glob('*.parquet'))
        f=pd.read_parquet(files,columns=['decision_time','asset','risk','valid','fold','cut','score','net'])
        f=f[f.valid].sort_values(['decision_time','asset']).reset_index(drop=True)
        f['logistic']=f.net if k=='N24' else f.score
        f['fold']=f.fold.str.replace('-','').astype(int)
        require(f.decision_time.max()<CFG.lock and not f.duplicated(['decision_time','asset']).any(),'clock')
        for policy,mask in policies(f,k):
            ev=events(f,mask&(f.decision_time>=start))
            settings=[Risk()]
            if scope=='full' and policy!='NO_TRADE':
                settings.extend([Risk(costs=1.5),Risk(costs=2.),Risk(latency=2),Risk(latency=5)])
            for c in settings:
                key=f'{k}_{policy}_{c.costs:g}_{c.latency}'
                info=dict(model=k,policy=policy,cost_scale=c.costs,latency=c.latency)
                l,b,rejected,error=execute(root,key,ev,c,stamp,verify)
                t,ret=days(key,b)
                full=summary(t,ret,l,b,ev,start,stop)
                board.append(dict(**info,**full,rejected=len(rejected),error=error,minute_dd=b.peak_drawdown.max()))
                if scope=='pilot' and len(l) and START+l.exit.max()*M>=stop:
                    full['final']=b.equity.iloc[-1]
                    full['total']=full['final']/1000-1
                require(abs(full['final']-1000*(1+full['total']))<1e-5,'equity')
                counts=rejected.code.value_counts()
                reject.append(dict(**info,**{why:int(counts.get(i,0)) for i,why in enumerate(REASONS) if i}))
                if c!=Risk():continue
                l=attribution(l)
                for axis,labels in [('trend',['bull','bear','sideways','unknown']),('volatility',['high','low','unknown'])]:
                    for state in labels:
                        x=l[l[axis]==state]
                        regimes.append(dict(**info,axis=axis,state=state,trades=len(x),pnl=x.net.sum(),mean_r=(x.net/x.initial_risk).mean()))
                for period,a,z in (windows(start) if scope=='full' else [('pilot',start,stop)]):
                    recent.append(dict(**info,period=period,**summary(t,ret,l,b,ev,a,z)))
                for _,(_,_,a,z) in [j for j in jobs(scope) if j[0]==k and j[1][2]>=start]:
                    folds.append(dict(**info,fold=pd.Timestamp(a,unit='ms').strftime('%Y-%m'),**summary(t,ret,l,b,ev,a,z)))
                ix=(t>=start)&(t<stop)
                eq=b.equity.to_numpy()[ix]
                path=pd.DataFrame(dict(day=t[ix]//DAY,ret=ret[ix],equity=eq,dd=1-eq/np.maximum.accumulate(np.r_[1000,eq])[1:]))
                paths.append(path.assign(**info))
                dates=pd.to_datetime(START+l.entry*M,unit='ms').dt.to_period('M')
                for month,g in path.groupby(pd.to_datetime(t[ix],unit='ms').to_period('M')):
                    monthly.append(dict(**info,month=str(month),trades=int((dates==month).sum()),equity=g.equity.iloc[-1],
                        total=(1+g.ret).prod()-1,dd=g.dd.max()))
            print('portfolio',k,policy,len(board),flush=True)
    pq(pd.concat(paths,ignore_index=True),root/'daily.parquet')
    b=pd.DataFrame(board)
    for label,data in dict(portfolio_comparison=b,cost_stress_test=b[b.latency==1],latency_stress_test=b[b.cost_scale==1],
        monthly_returns=monthly,monthly_trade_counts=pd.DataFrame(monthly).drop(columns=['equity','total','dd']),
        recent_performance=recent,market_regime_performance=regimes,signal_rejections=reject,portfolio_folds=folds).items():
        csv(pd.DataFrame(data),r/(label+'.csv'))

def inference():
    root=ROOT/'full';r=REPORT/'full'
    results=[]
    def pair(x,key,policy,metric):
        require(x.notna().all(),'unpaired')
        for block in [7,28]:
            low,high,p=adjusted(x.to_numpy(),block)
            results.append(dict(model=key,policy=policy,metric=metric,block=block,days=len(x),improvement=x.mean(),low=low,high=high,p=p))
    f=pd.read_parquet(root/'loss.parquet')
    loss=f[f.day>=COMMON//DAY].pivot(index='day',columns='model',values='ll').sort_index()
    for k in ['M1','M2','M3','M4']:pair(loss.M0-loss[k],k,'logistic','loss_reduction')
    for policy,x in pd.read_parquet(root/'daily.parquet').groupby('policy'):
        if policy=='NO_TRADE':continue
        ret=x.pivot(index='day',columns='model',values='ret').sort_index()
        for k in ret:
            if k!='M0':pair(ret[k]-ret.M0,k,policy,'daily_return')
    tab=pd.DataFrame(results)
    tab['adjusted']=np.minimum(1,tab.p*tab.groupby('metric').p.transform('size'))
    csv(tab,r/'statistical_validation.csv')

