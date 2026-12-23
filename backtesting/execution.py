"""Chronological execution. Inputs contain no label, exit, excursion or future eligibility."""
from numba import njit
import numpy as np

REASONS=['FILLED','duplicate','opposite','symbol_block','cooldown','slots','daily_halt',
         'no_quote','invalid_stop','min_quantity','cash_margin','risk_budget','exposure',
         'correlated','no_liquidity','spot_short','partial_disabled','late','no_mark']
EXITS=['','SL','TP','timeout','gap_SL','gap_TP','ambiguous_SL','ambiguous_TP','liquidation','unresolved','end']
LEDGER='signal entry exit asset side fold qty entry_price exit_price stop target margin initial_risk gross commission spread slippage funding adjustment net reason ev_r planned_risk partial regime unresolved'.split()
DAILY='equity cash reserved unrealized minutes utilization exposure risk halt breach peak_drawdown'.split()

@njit(cache=True)
def correlated(x,y,k):
    # Trailing closed 15m log returns. Missing history counts as correlated.
    if k<97*15:return True
    sx=sy=xx=yy=xy=0.
    for j in range(k-1,k-1-96*15,-15):
        if min(x[j,3],x[j-15,3],y[j,3],y[j-15,3])<=0:return True
        a=np.log(x[j,3]/x[j-15,3])
        b=np.log(y[j,3]/y[j-15,3])
        sx+=a;sy+=b;xx+=a*a;yy+=b*b;xy+=a*b
    denom=(96*xx-sx*sx)*(96*yy-sy*sy)
    return denom<=0 or abs(96*xy-sx*sy)>=.7*np.sqrt(denom)

@njit(cache=True)
def size(capital,equity,free,price,dist,lev,friction,buffer,step,risk,available,room,volume):
    loss=dist+price*(2*friction+buffer)
    desired=min(capital*risk,available)/loss
    cash=free/(price*(1/lev+friction))
    qty=min(desired,cash,room/price,volume/price)
    return max(0.,np.floor(qty/step+1e-10)*step),desired,loss

@njit(cache=True)
def simulate(tapes,events,filters,config,first,last,hold_only=False):
    (initial,fraction,slots,risk_limit,daily_limit,leverage,compound,symbol_limit,total_limit,
     cluster,cooldown,scale,latency,maintenance,buffer,participation,dd_trigger,horizon,
     stop_factor,target,optimistic,partial,penalty)=config
    fee=.0004*scale
    friction=.0006*scale
    cash=equity=peak=day_open=initial
    n=len(events)
    # Live slot refers to the row in the execution ledger.
    log=np.zeros((n,26))
    rejects=np.zeros(n,np.int16)
    daily=np.zeros(((last-first+1439)//1440,11))
    active=np.full(int(slots),-1,np.int64)
    prev=np.zeros(int(slots))
    next_ok=np.zeros(7,np.int64)
    seen=np.full((14,2),-1,np.int64)
    count=idx=0
    gross_open=reserved=open_risk=0.
    halt=False
    for k in range(first,last):
        day=(k-first)//1440
        if (k-first)%1440==0:
            day_open=equity
            halt=False
        # At the opening timestamp use only previous marks, past liquidity and current open.
        while idx<n and events[idx,0]+int(latency)<=k:
            j=idx
            idx+=1
            signal=int(events[j,0])
            a=int(events[j,1])
            side=int(events[j,2])
            u=a%7
            if seen[a,int(side>0)]==signal:
                rejects[j]=1;continue
            seen[a,int(side>0)]=signal
            if a<7 and side<0:
                rejects[j]=15;continue
            if halt or equity<=0:
                rejects[j]=6;continue
            free_slot=-1
            linked=0.
            for b in range(len(active)):
                z=active[b]
                if z<0:
                    free_slot=b;continue
                other=int(log[z,3])
                if other%7==u:
                    rejects[j]=2 if log[z,4]!=side else 3
                if correlated(tapes[a],tapes[other],signal):
                    linked+=log[z,6]*prev[b]
            if rejects[j]:continue
            if k<next_ok[u]:
                rejects[j]=4;continue
            if free_slot<0:
                rejects[j]=5;continue
            x=tapes[a]
            e=x[k,0]
            if signal<1 or e<=0 or x[signal-1,3]<=0 or not np.isfinite(e):
                rejects[j]=7;continue
            if a>=7 and (x[k-1,5]<=0 or not np.isfinite(x[k-1,8])):
                rejects[j]=18;continue
            if not hold_only and k+int(horizon)>last:
                rejects[j]=17;continue
            tick,step,minqty,minval=filters[a]
            e=side*np.ceil(side*e/tick-1e-8)*tick
            anchor=x[signal-1,3]
            sl=side*np.floor(side*anchor*(1-side*events[j,3]*stop_factor)/tick)*tick
            dist=side*(e-sl)
            tp=side*np.ceil(side*(e+side*dist*target)/tick)*tick
            if dist<=0 or min(tp,sl)<=0:
                rejects[j]=8;continue
            lev=leverage if a>=7 else 1.
            risk_room=equity*risk_limit-open_risk
            room=min(symbol_limit*equity,total_limit*equity-gross_open)
            related=cluster*equity-linked
            liquid=x[k-1,4]*participation
            cap=equity if compound else initial
            if equity<=peak*(1-dd_trigger):cap*=.5
            if risk_room<=0:
                rejects[j]=11;continue
            qty,want,loss=size(cap,equity,cash,e,dist,lev,friction,buffer,step,fraction,risk_room,
                               min(room,related),liquid)
            if hold_only:
                qty=np.floor(cash/(1+friction)/e/step)*step
                want=qty
                sl=0.;tp=1e30
            if qty<minqty or qty*e<minval:
                minimum=max(minqty*e,minval)
                code=9
                if cash<minimum*(1/lev+friction):code=10
                elif liquid<minimum:code=14
                elif room<minimum:code=12
                elif related<minimum:code=13
                elif risk_room<minimum*loss/e:code=11
                rejects[j]=code;continue
            if not partial and qty+step<want:
                rejects[j]=16;continue
            val=e*qty
            margin=val/lev
            if margin+friction*val>cash+1e-8:
                rejects[j]=10;continue
            cash-=margin+friction*val
            equity-=friction*val
            gross_open+=val
            reserved+=margin
            open_risk+=qty*loss
            r=log[count]
            r[0]=signal;r[1]=k;r[3]=a;r[4]=side;r[5]=events[j,4]
            r[6]=qty;r[7]=e;r[9]=sl;r[10]=tp;r[11]=margin;r[12]=qty*loss
            r[21]=events[j,5];r[22]=events[j,3];r[23]=qty+step<want
            if signal>1440 and x[signal-1441,3]>0:
                ret=anchor/x[signal-1441,3]-1
                r[24]=1 if ret>.02 else (-1 if ret<-.02 else 0)
            active[free_slot]=count
            prev[free_slot]=e
            count+=1
        unreal=gross_open=0.
        exposed=False
        for b in range(len(active)):
            z=active[b]
            if z<0:continue
            exposed=True
            r=log[z]
            a=int(r[3])
            d=r[4];q=r[6];e=r[7];sl=r[9];tp=r[10]
            o,h,l,c,vol,mark,mh,ml,fund=tapes[a][k]
            if a>=7 and k>r[1] and np.isfinite(fund):
                r[17]+=q*d*fund
            last_price=prev[b]
            bad=min(o,h,l,c,mark,ml,mh)<=0 or not np.isfinite(o+h+l+c+mark+mh+ml+fund)
            reason=0
            price=c
            if bad and not hold_only:
                price=last_price*(1-d*penalty)
                reason=9
                r[25]=1
            elif a>=7 and r[11]+d*q*((ml if d>0 else mh)-e)-r[17]<=maintenance*q*(ml if d>0 else mh):
                reason=8
                price=ml if d>0 else mh
            elif hold_only:
                if bad:
                    r[25]=1
                    mark=last_price
                    price=last_price
            elif d*(o-sl)<=0:
                price=o;reason=4
            elif d*(o-tp)>=0:
                price=tp;reason=5
            else:
                win=d*((h if d>0 else l)-tp)>=0
                lose=d*((l if d>0 else h)-sl)<=0
                if win and lose:
                    price=tp if optimistic else sl
                    reason=7 if optimistic else 6
                elif lose:
                    price=sl;reason=1
                elif win:
                    price=tp;reason=2
                elif k+1-r[1]>=horizon:
                    reason=3
            if k==last-1 and not reason:reason=10
            if reason:
                tick=filters[a,0]
                price=max(tick,d*np.floor(d*price/tick+1e-8)*tick)
                total=q*(e+price)
                gross=d*q*(price-e)
                release=r[11]+gross-q*price*friction-r[17]
                adj=max(0.,-release) if a>=7 else 0.
                cash+=release+adj
                reserved-=r[11]
                open_risk-=r[12]
                r[2]=k;r[8]=price;r[13]=gross;r[14]=fee*total
                r[15]=r[16]=.0001*scale*total
                r[18]=adj;r[19]=gross-friction*total-r[17]+adj;r[20]=reason
                active[b]=-1
                next_ok[a%7]=k+1+int(cooldown)
            else:
                gross_open+=q*mark
                unreal+=d*q*(mark-e)-r[17]
                prev[b]=mark
        equity=cash+reserved+unreal
        peak=max(peak,equity)
        halt=halt or equity<=day_open*(1-daily_limit)
        w=daily[day]
        w[0]=equity;w[1]=cash;w[2]=reserved;w[3]=unreal
        w[4]+=int(exposed);w[5]+=reserved/max(equity,1e-9)/1440
        w[6]=max(w[6],gross_open/max(equity,1e-9))
        w[7]=max(w[7],open_risk/max(equity,1e-9))
        w[8]=int(halt)
        if not hold_only and (open_risk>risk_limit*equity+1e-7 or cash< -1e-6 or gross_open>total_limit*equity+1e-7):
            w[9]+=1
        w[10]=max(w[10],1-equity/peak)
    rejects[idx:]=17
    return log[:count].copy(),daily,rejects

