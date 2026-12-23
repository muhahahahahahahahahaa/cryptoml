# Spot-only extension of backtesting.execution. All indexes refer to closed development minutes.
from backtesting.execution import correlated,size,REASONS,LEDGER
from numba import njit
import numpy as np
COLUMNS=LEDGER+' remaining stop_now next_target fills pending level entry_row fill1_at fill1_qty fill1_px fill2_at fill2_qty fill2_px fill3_at fill3_qty fill3_px activated'.split()
CODES=REASONS+['structure_missing','structure_bounds','cost_filter','partial_minimum']
@njit(cache=True)
def simulate(tapes,events,filters,config,first,last,):
    hold_only=False
    (initial,fraction,slots,risk_limit,daily_limit,leverage,compound,symbol_limit,total_limit,
     cluster,cooldown,scale,latency,maintenance,buffer,participation,dd_trigger,horizon,
     stop_factor,target,optimistic,partial,penalty)=config
    fee=.0004*scale
    friction=.0006*scale
    cash=equity=peak=day_open=initial
    n=len(events)
    # Live slot refers to the row in the execution ledger.
    log=np.zeros((n,43))
    rejects=np.zeros(n,np.int16)
    daily=np.zeros(((last-first+1439)//1440,14))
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
            stop_factor,target,horizon,cap_r=events[j,6:10]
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
                    linked+=log[z,26]*prev[b]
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
            if cap_r>0 and .0012/(events[j,3]*stop_factor)>cap_r:
                rejects[j]=21;continue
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
            r[26]=qty;r[27]=sl;r[28]=tp;r[31]=0.;r[32]=j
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
            a=int(r[3]);x=tapes[a]
            q=r[26];e=r[7];sl=r[27];tp=r[28]
            tick,step,minqty,minval=filters[a]
            o,h,l,c,vol,mark,mh,ml,fund=x[k]
            bad=min(o,h,l,c,mark,ml,mh)<=0 or not np.isfinite(o+h+l+c+mark+mh+ml+fund)
            dist=e-r[9]
            atr=x[int(r[0])-1,3]*r[22]/1.5
            hit=False
            for leg in range(4):
                reason=0;price=c
                if bad:
                    reason=9;price=prev[b]*(1-penalty);r[25]=1
                elif o<=sl:
                    reason=4;price=o
                elif r[30]>0:
                    reason=11;price=o
                elif o>=tp:
                    reason=5;price=tp
                elif l<=sl:
                    reason=6 if h>=tp else 1;price=sl
                elif h>=tp:
                    reason=2;price=tp
                elif k+1-r[1]>=events[int(r[32]),8]:reason=3
                elif k==last-1:reason=10
                if not reason:break
                fill=0;part=q
                price=max(tick,np.floor(price/tick+1e-8)*tick)
                total=part*(e+price)
                gross=part*(price-e)
                cash+=part*e+gross-part*price*friction
                reserved-=part*e
                open_risk-=r[12]*part/r[6]
                r[2]=k;r[8]+=price if part==r[6] else price*part/r[6];r[13]+=gross;r[14]+=fee*total
                r[15]+=.0001*scale*total;r[16]+=.0001*scale*total
                r[19]+=gross-friction*total;r[20]=reason
                r[33+3*fill]=k;r[34+3*fill]=part;r[35+3*fill]=price;r[29]+=1
                q-=part;r[26]=q
                if q<=0:
                    active[b]=-1
                    next_ok[a]=k+1+int(cooldown)
                    break
            if q>0:
                gross_open+=q*mark
                unreal+=q*(mark-e)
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
        w[11]+=int(open_risk>risk_limit*equity+1e-7)
        w[12]+=int(equity<=day_open*(1-daily_limit))
        w[13]+=int(halt)
        if not hold_only and (open_risk>risk_limit*equity+1e-7 or cash< -1e-6 or gross_open>total_limit*equity+1e-7):
            w[9]+=1
        w[10]=max(w[10],1-equity/peak)
    rejects[idx:]=17
    return log[:count].copy(),daily,rejects



@njit(cache=True)
def matched(tapes,ev,filt,cfg,first,last,):
    records=np.zeros((len(ev),43))
    codes=np.zeros(len(ev),np.int16)
    for j in range(len(ev)):
        k=int(ev[j,0])+int(cfg[12])
        if k>=last:
            codes[j]=17;continue
        l,b,r=simulate(tapes,ev[j:j+1],filt,cfg,k,min(k+int(ev[j,8]),last))
        codes[j]=r[0]
        if len(l):
            records[j]=l[0]
            records[j,32]=j
    return records[codes==0],codes

