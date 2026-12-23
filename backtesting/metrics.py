import numpy as np
import pandas as pd
from .config import *

def bootstrap(ret,block,runs=10000,seed=9300):
    rng=np.random.default_rng(seed)
    n=len(ret)
    vals=[]
    for j in range(0,runs,200):
        start=rng.integers(0,n,(min(200,runs-j),(n+block-1)//block))
        ix=((start[:,:,None]+np.arange(block))%n).reshape(len(start),-1)[:,:n]
        eq=np.cumprod(1+ret[ix],axis=1)
        peak=np.maximum(1.,np.maximum.accumulate(eq,axis=1))
        vals.append(np.column_stack([eq[:,-1]*1000,(1-eq/peak).max(1),eq.min(1)]))
    x=np.vstack(vals)
    out=dict(block=block,runs=runs,negative=(x[:,0]<1000-1e-8).mean(),ruin50=(x[:,2]<=.5).mean())
    for level in [10,20,30,50]:
        out[f'dd{level}']=(x[:,1]>=level/100).mean()
    for key,col in [('final',0),('drawdown',1)]:
        for q in (2.5,5,25,50,75,95,97.5):
            out[key+str(q)]=np.percentile(x[:,col],q)
    return out,np.histogram(x[:,0],bins=32)

def consecutive(a):
    z=np.flatnonzero(~np.r_[False,a,False])
    return int(np.max(np.diff(z)-1))

def performance(b,l,c,first,cp):
    dates=pd.date_range(pd.Timestamp(START+first*M,unit='ms',tz='UTC'),periods=len(b),freq='D')
    equity=b.equity.to_numpy()
    returns=equity/np.r_[c.initial,equity[:-1]]-1
    b['date']=dates
    b['daily_return']=returns
    b['drawdown']=1-equity/np.maximum(c.initial,np.maximum.accumulate(equity))
    b['realized_pnl']=b.equity-b.unrealized-c.initial
    b['exposure_time']=b.minutes/1440
    def period(freq):
        s=pd.Series(1+returns,index=dates.strftime(freq))
        return s.groupby(level=0).prod().sub(1).reset_index().set_axis(['period','return'],axis=1)
    month,year=period('%Y-%m'),period('%Y')
    pnl=l.sort_values('exit').net
    win=pnl[pnl>0];loss=pnl[pnl<0]
    ratio=equity[-1]/c.initial
    annual=ratio**(365/len(b))-1 if len(b)>=365 and ratio>0 else np.nan
    mdd=b.peak_drawdown.max()
    downside=np.sqrt(np.mean(np.minimum(returns,0)**2))
    trough=b.drawdown.argmax()
    rec=np.flatnonzero(b.drawdown.to_numpy()[trough:]<1e-10)
    metrics=dict(initial=c.initial,final=equity[-1],total_return=ratio-1,annualized=annual,max_drawdown=mdd,
        daily_max_drawdown=b.drawdown.max(),drawdown_days=consecutive(b.drawdown>1e-10),
        recovery_days=rec[0] if len(rec) else np.nan,sharpe=np.sqrt(365)*returns.mean()/returns.std() if returns.std() else np.nan,
        sortino=np.sqrt(365)*returns.mean()/downside if downside else np.nan,calmar=annual/mdd if mdd else np.nan,
        profit_factor=win.sum()/(-loss.sum()) if len(loss) else np.nan,win_rate=(pnl>0).mean(),avg_win=win.mean(),
        avg_loss=loss.mean(),expectancy=pnl.mean(),mean_r=(l.net/l.initial_risk).mean(),
        wins=consecutive(pnl>0),losses=consecutive(pnl<0),trades=len(l),per_day=len(l)/len(b),
        holding=(l.exit-l.entry+1).mean(),exposure_time=b.exposure_time.mean(),utilization=b.utilization.mean(),
        commission=l.commission.sum(),spread=l.spread.sum(),slippage=l.slippage.sum(),funding=l.funding.sum(),
        liquidations=(l.reason==8).sum(),unresolved=l.unresolved.sum(),partial=l.partial.sum(),
        rejected=cp['rejected'],halt_days=b.halt.sum(),limit_breach_minutes=b.breach.sum(),largest_loss=loss.min(),
        worst_day=returns.min(),worst_month=month['return'].min(),best_month=month['return'].max(),reconciliation=cp['error'])
    return metrics,month,year

def concentration(l):
    rows=[]
    if l.empty:return rows
    def drop(name,mask):
        rows.append(dict(diagnostic=name,removed=mask.sum(),remaining_pnl=l.net[~mask].sum(),removed_pnl=l.net[mask].sum()))
    drop('without_2020_12',l.fold==202012)
    drop('without_best_fold',l.fold==l.groupby('fold').net.sum().idxmax())
    drop('without_best_symbol',l.symbol==l.groupby('symbol').net.sum().idxmax())
    drop('without_DOGE_SHIB',l.symbol.str.contains('DOGE|SHIB'))
    for sym in SPOT:
        drop('without_'+sym,l.symbol.str.removeprefix('1000')==sym)
    winners=l[l.net>0]
    for pct in (1,5):
        drop(f'without_top_{pct}pct_winners',l.index.isin(winners.nlargest(int(np.ceil(len(winners)*pct/100)),'net').index))
    days=l.exit//1440
    for k in (1,5):
        drop('without_best_days_'+str(k),days.isin(l.groupby(days).net.sum().nlargest(k).index))
    return rows
