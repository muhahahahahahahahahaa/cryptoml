from .config import *
from research.exits.metrics import metrics,enrich,efficiency,recent_ranges
from research.exits.kernel import CODES

def returns(b):
    eq=b.equity.to_numpy()
    return eq/np.r_[1000,eq[:-1]]-1
@lru_cache(None)
def liquidity(a):
    return pd.Series(tape()[a][14::15,4]).rolling(96,min_periods=96).median().shift().to_numpy()
def liquid(v,med):
    return np.where(np.isfinite(v+med)&(med>0),np.where(v>=med,'high','low'),'unknown')
def regimes(l):
    l['liquidity']='unknown'
    for asset,ix in l.groupby('asset').indices.items():
        s=l.signal.to_numpy(int)[ix]
        a=int(asset)
        l.loc[ix,'liquidity']=liquid(tape()[a][s-1,4],liquidity(a)[s//15-1])
    return l
def groups(l,info):
    for axis,labels in [('symbol',SPOT),('trend',['bull','bear','sideways','unknown']),('volatility',['high','low','unknown']),('liquidity',['high','low','unknown'])]:
        for label in labels:
            y=l[l[axis]==label]
            yield dict(**info,axis=axis,state=label,n=len(y),pnl=y.net.sum(),win=(y.net>0).mean(),mean_r=y.R.mean())
PERIODS={'common':(COMMON,LOCK),**{k:(max(a,COMMON),b) for k,(a,b) in recent_ranges().items() if k in ['2022','2023','2024','2025','last6','last12','last24']}}
def recent(info,x,l):
    for tag,(a,b) in PERIODS.items():
        z=x[(DAYS>=a)&(DAYS<b)]
        eq=np.r_[1,np.cumprod(1+z)]
        tr=l[(l.entered>=a)&(l.entered<b)]
        yield dict(**info,period=tag,total=eq[-1]-1,dd=(1-eq/np.maximum.accumulate(eq)).max(),
            trades=len(tr),net=tr.net.sum(),expectancy=tr.net.mean(),sharpe=z.mean()/z.std()*np.sqrt(365) if z.std()>0 else np.nan)
def monthly(info,x,l,b):
    dates=pd.to_datetime(DAYS,unit='ms').to_period('M')
    counts=pd.to_datetime(l.entered,unit='ms').dt.to_period('M').value_counts()
    for k,g in pd.Series(x).groupby(dates):
        yield dict(**info,month=str(k),trades=counts.get(k,0),total=(1+g).prod()-1,equity=b.equity.iloc[g.index[-1]])
def summary(info,l,b,z):
    x=returns(b)
    mon=list(monthly(info,x,l,b))
    peak=0;longest=0;trough=0;recover=0;high=1000;low=1000
    for i,v in enumerate(b.equity,1):
        if v>=high:
            if low<high:recover=max(recover,i-trough)
            high=low=v;peak=i
        else:
            if v<low:low=v;trough=i
            longest=max(longest,i-peak)
    row=dict(**info,**metrics(l,b),geometric_month=(b.equity.iloc[-1]/1000)**(1/42)-1,
        active_days=pd.to_datetime(l.entered,unit='ms').dt.normalize().nunique(),
        max_idle_days=np.diff(np.r_[COMMON,np.sort(l.entered.to_numpy()),LOCK]).max()/DAY,
        zero_months=sum(a['trades']==0 for a in mon),trades_month=len(l)/42,capital_utilization=b.utilization.mean(),
        commission=l.commission.sum(),slippage=l.slippage.sum(),spread=l.spread.sum(),worst_day=x.min(),worst_month=min(a['total'] for a in mon),
        underwater_days=longest,completed_recovery_days=recover,still_underwater=low<high,
        risk_minutes=b.risk_minutes.sum(),loss_minutes=b.loss_minutes.sum(),halt_minutes=b.halt_minutes.sum(),breach_minutes=b.breach.sum(),
        rejected=(z.code!=0).sum(),signals=len(z),gross_expectancy=l.gross.mean(),median_r=l.R.median(),unresolved_rate=l.unresolved.mean())
    return row,mon
def rec(e,p,z,l):
    lookup=l.set_index('entry_row')
    for i in list(l.entry_row.iloc[:2].astype(int))+list(z[z.code>0].groupby('code').head(1).index):
        f=z.loc[i];s=int(f.signal);a=int(f.asset)
        price=tape()[a][s-1,3]
        x=lookup.loc[i] if i in lookup.index else None
        ok=x is not None
        if ok:
            atr=price*x.planned_risk/1.5
            price=x.entry_price;stop=x.stop;target=x.target;qty=x.qty;risk=x.initial_risk
        else:
            atr=price*.0012/f.cost_r/f.sl
            stop=target=qty=risk=np.nan
        yield dict(entry=e,model=ENTRIES[e][0],symbol=SPOT[a],signal_time=START+s*M-1,market='Spot',direction='LONG',
            entry_reference=price,execution='rounded open +1m' if ok else 'prior close reference',stop_loss=stop,take_profit=target,
            stop_distance=price-stop,tp_distance=target-price,risk_reward=f.tp,atr=atr,estimated_cost_r=f.cost_r,
            estimated_cost_bps=12,risk_usdt=risk,quantity=qty,notional=price*qty,maximum_holding_minutes=f.hold,
            policy=p,exit_policy=next(key for key,v in POL.items() if tuple(v.values())==(f.sl,f.tp,f.hold,f.cap)),
            decision='LONG' if ok else 'NO_TRADE',reason='' if ok else CODES[int(f.code)])

