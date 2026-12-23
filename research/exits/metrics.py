"""Evaluation only. Nothing here is visible to execution."""
from .replay import *
from strategy_validation.performance import recent_ranges
from numba import njit
@njit(cache=True)
def diagnostic(xs,records):
    out=np.full((len(records),6),np.nan)
    for i in range(len(records)):
        a,start,end,e,stop,reason=records[i]
        x=xs[int(a)]
        start=int(start);end=int(end)
        if start+240>len(x):continue
        hi=lo=e
        recover=0.
        for k in range(start,start+240):
            if x[k,2]<=0 or not np.isfinite(x[k,2]+x[k,1]):
                hi=np.nan;break
            hi=max(hi,x[k,1]);lo=min(lo,x[k,2])
            if k>end and x[k,1]>=e:recover=1.
        if np.isfinite(hi):
            out[i,0]=(hi-e)/(e-stop)
            out[i,1]=(lo-e)/(e-stop)
            if reason in (1,4,6) and end+1<start+240:out[i,2]=recover
        hi=lo=e
        for k in range(start,end+1):
            if x[k,2]<=0 or not np.isfinite(x[k,2]+x[k,1]):
                hi=np.nan;break
            hi=max(hi,x[k,1]);lo=min(lo,x[k,2])
        if np.isfinite(hi):
            out[i,3]=(hi-e)/(e-stop);out[i,4]=(lo-e)/(e-stop)
            out[i,5]=(hi-e)/e
    return out

def enrich(l):
    l=l.copy()
    l['R']=l.net/l.initial_risk
    l['duration']=l.exit-l.entry+1
    l['tp']=l.reason.isin([2,5])
    l['sl']=l.reason.isin([1,4,6])
    l['timeout']=l.reason.eq(3)
    l['entered']=START+l.entry*M
    l['symbol']=l.asset.map(dict(enumerate(SPOT)))
    l['trend']='unknown'
    l['volatility']=np.where(l.planned_risk>=.01,'high','low')
    for a,idx in l.groupby('asset').indices.items():
        z=tape()[int(a)]
        s=l.signal.to_numpy(int)[idx]
        old=z[s-1441,3];cur=z[s-1,3]
        ret=cur/np.where(old>0,old,1)-1
        l.loc[idx,'trend']=np.where((old>0)&np.isfinite(old),np.where(ret>.02,'bull',np.where(ret<-.02,'bear','sideways')),'unknown')
    return l
def efficiency(l):
    z=diagnostic(tape(),l[['asset','entry','exit','entry_price','stop','reason']].to_numpy(float))
    l[['mfe240','mae240','recovered','mfe','mae','peak']]=z
    l['capture']=l.net/(l.peak*l.qty*l.entry_price).where(l.peak>1e-10)
    l['giveback']=l.peak*l.qty*l.entry_price-l.net
    reach=l.mfe240.dropna()
    return dict(mfe=l.mfe.mean(),mae=l.mae.mean(),capture=l.net[l.peak.notna()].sum()/(l.peak*l.qty*l.entry_price).sum() if (l.peak*l.qty*l.entry_price).sum()>0 else np.nan,giveback=l.giveback.mean(),
        recovery_after_stop=l.recovered.mean(),diagnostic_n=len(reach),mfe240=reach.mean(),mae240=l.mae240.mean(),
        timeout_net=l.net[l.timeout].sum(),timeout_win=(l.net[l.timeout]>0).mean(),
        timeout_count=l.timeout.sum(),time_to_target=l.duration[l.tp].mean(),time_to_stop=l.duration[l.sl].mean(),
        conditional_r=l.R[l.mfe240>=1].mean(),**{f'reach_{v}':(reach>=v).mean() for v in [.5,1,1.5,2,3,4]})

def metrics(l,b):
    eq=np.r_[1000.,b.equity.to_numpy()]
    ret=eq[1:]/eq[:-1]-1
    dd=1-eq/np.maximum.accumulate(eq)
    loss=l.net[l.net<0];wins=l.net[l.net>0]
    streak=worst=0
    for p in l.sort_values('exit').net:
        streak=streak+1 if p<0 else 0
        worst=max(worst,streak)
    annual=(eq[-1]/1000)**(365/len(b))-1
    down=np.sqrt(np.mean(np.minimum(ret,0)**2))
    return dict(initial=1000,final=eq[-1],total=eq[-1]/1000-1,annual=annual,minute_dd=b.peak_drawdown.max(),daily_dd=dd.max(),
        sharpe=np.mean(ret)*np.sqrt(365)/ret.std() if ret.std()>0 else np.nan,
        sortino=ret.mean()*np.sqrt(365)/down if down else np.nan,calmar=annual/dd.max() if dd.max() else np.nan,
        profit_factor=wins.sum()/(-loss.sum()) if len(loss) else np.nan,trades=len(l),win=(l.net>0).mean(),
        tp=l.tp.mean(),sl=l.sl.mean(),timeout=l.timeout.mean(),avg_win=wins.mean(),avg_loss=loss.mean(),
        realized_r=l.R.mean(),expectancy=l.net.mean(),mean_hold=l.duration.mean(),exposure=b.minutes.mean()/1440,
        turnover=(l.qty*(l.entry_price+l.exit_price)).sum()/eq.mean(),cost=(l.commission+l.spread+l.slippage).sum(),
        partial_count=(l.fills>1).sum(),partial_net=l.net[l.fills>1].sum(),be_count=((l.activated>0)&l.sl).sum(),
        trades_day=len(l)/len(b),loss_streak=worst,recovery_days=np.max(np.diff(np.r_[np.where(dd==0)[0],len(dd)])-1),
        over_budget=(l.R< -1).sum(),worst_r=l.R.min(),unresolved=l.unresolved.sum())

def recommendation(e,name,frame,status,l):
    model,policy=ENTRIES[e]
    c,mode,cap=PLANS[name]
    g=l.set_index('entry_row')
    examples=list(l.entry_row.iloc[:1].astype(int))
    examples+=list(status[status.portfolio>0].groupby('portfolio').head(1).index)
    for i in examples:
        f=frame.iloc[i];a=int(f.asset);s=int(f.signal)
        reason=CODES[int(status.portfolio.iloc[i])]
        ok=reason=='FILLED'
        tick=filters()[a,0]
        price=tape()[a][s-1,3]
        q=sl=t1=t2=t3=risk=qty1=qty2=qty3=rr=np.nan
        cost_r=.0012/f.risk
        if ok:
            x=g.loc[i]
            price=x.entry_price;q=x.qty;sl=x.stop;risk=x.initial_risk
            dist=price-sl
            t1=x.target if mode!=12 else np.nan
            rr=(t1-price)/dist
            cost_r=.0012*price/dist
            qty1,qty2,qty3=100.,0.,0.
            if mode in (8,9,10):
                t2=np.ceil((price+2*dist)/tick)*tick
                qty1,qty2=(50.,50.) if mode!=9 else (40.,30.)
                if mode==9:t3=np.ceil((price+3*dist)/tick)*tick;qty3=30.
                rr=(qty1+qty2*2+qty3*3)/100
            if mode==12:qty1=0.
        yield dict(symbol=SPOT[a],market='Spot',direction='LONG',signal_time=int(f.decision_time)-1,entry_reference=price,
            entry_valid_until=int(f.decision_time)+M,entry_model=model,entry_policy=policy,exit_policy=name,
            stop_loss=sl,stop_distance_percent=100*(price-sl)/price,tp1=t1,tp2=t2,tp3=t3,tp1_quantity_percent=qty1,
            tp2_quantity_percent=qty2,tp3_quantity_percent=qty3,risk_reward=rr,planned_risk_usdt=risk,position_quantity=q,
            position_notional=q*price,estimated_cost=.0012*q*price,estimated_cost_r=cost_r,maximum_holding_minutes=c.hold,
            trailing_stop_enabled=mode==7,break_even_enabled=mode in (5,6,10),data_quality_status='missing' if reason in ['structure_missing','no_quote'] else 'available',
            research_decision='LONG' if ok else 'NO_TRADE',rejection_reason='' if ok else reason)

