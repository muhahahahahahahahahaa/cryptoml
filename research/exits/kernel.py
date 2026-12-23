# Spot-only extension of backtesting.execution. All indexes refer to closed development minutes.
from backtesting.execution import correlated,size,REASONS,LEDGER
from numba import njit
import numpy as np
COLUMNS=LEDGER+' remaining stop_now next_target fills pending level entry_row fill1_at fill1_qty fill1_px fill2_at fill2_qty fill2_px fill3_at fill3_qty fill3_px activated'.split()
CODES=REASONS+['structure_missing','structure_bounds','cost_filter','partial_minimum']
@njit(cache=True)
def levels(x,s):
    # 96 fully completed quarter hours. A pivot requires two later completed bars.
    low=np.empty(96);high=np.empty(96)
    if s<1440:return 0.,0.,0.
    for i in range(96):
        j=s-1440+i*15
        low[i]=np.min(x[j:j+15,2]);high[i]=np.max(x[j:j+15,1])
        if low[i]<=0 or not np.isfinite(low[i]+high[i]):return 0.,0.,0.
    anchor=x[s-1,3]
    swing=support=resistance=0.
    for i in range(2,94):
        if low[i]<min(low[i-2],low[i-1],low[i+1],low[i+2]):
            swing=low[i]
            if swing<anchor:support=max(swing,support)
        if high[i]>max(high[i-2],high[i-1],high[i+1],high[i+2]) and high[i]>anchor:
            if resistance==0 or high[i]<resistance:resistance=high[i]
    return swing,support,resistance

@njit(cache=True)
def tighten(mode,e,dist,sl,high,tick,friction,atr):
    if mode==5 or mode==10:v=e
    elif mode==6:v=e*(1+friction)/(1-friction)
    elif mode==7:v=high-1.5*atr
    else:return sl
    return max(sl,np.floor(v/tick+1e-8)*tick if mode==7 else np.ceil(v/tick-1e-8)*tick)

@njit(cache=True)
def portion(q,step,mode,number):
    if mode==9 and number<2:return np.floor(q*(.4 if number==0 else .3)/step+1e-9)*step
    if mode in (8,10) and number==0:return np.floor(q*.5/step+1e-9)*step
    return q

@njit(cache=True)
def simulate(tapes,events,filters,config,first,last,mode=0,cap_r=0.,buffer_atr=.2,min_atr=.5,max_atr=5.):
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
            level=0.
            atr=anchor*events[j,3]/1.5
            if mode in (1,2,3,4,11):
                swing,support,resistance=levels(x,signal)
                level=swing if mode in (1,11) else (resistance if mode==3 else support)
                if level<=0:
                    rejects[j]=19;continue
                if mode in (1,2):
                    sl=np.floor((level-buffer_atr*atr)/tick)*tick
                    dist=e-sl
                    tp=np.ceil((e+dist*target)/tick)*tick
                    if dist<min_atr*atr or dist>max_atr*atr or level>=e:
                        rejects[j]=20;continue
                elif mode==3:
                    tp=np.floor((level-buffer_atr*atr)/tick)*tick
                    if tp<=e or tp-e>max_atr*2*atr:
                        rejects[j]=20;continue
                elif level>=e:
                    rejects[j]=20;continue
            if cap_r>0 and 2*friction/events[j,3]>cap_r:
                rejects[j]=21;continue
            if mode in (8,9,10):tp=np.ceil((e+dist)/tick)*tick
            if mode==12:tp=1e30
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
            if mode in (8,9,10):
                unit=portion(qty,step,mode,1 if mode==9 else 0)
                if unit<minqty or unit*e<minval:
                    rejects[j]=22;continue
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
            r[26]=qty;r[27]=sl;r[28]=tp;r[31]=level;r[32]=j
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
                elif k+1-r[1]>=horizon:reason=3
                elif k==last-1:reason=10
                if not reason:break
                win=reason in (2,5)
                fill=int(r[29])
                part=min(q,portion(r[6],step,mode,fill)) if win else q
                if q-part<step*.5:part=q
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
                hit=True
                tp=np.ceil((e+dist*(fill+2))/tick)*tick
                r[28]=tp
            if q>0:
                gross_open+=q*mark
                unreal+=q*(mark-e)
                prev[b]=mark
                if mode in (5,6,7,10) and (r[42]>0 or h>=e+dist):
                    if not r[42]:r[42]=k+1
                    r[27]=tighten(mode,e,dist,sl,h,tick,friction,atr)
                if mode in (4,11) and (k+1)%15==0:
                    if mode==11:
                        pivot,_,_=levels(x,k+1)
                        r[31]=max(r[31],pivot)
                    if c<r[31]-buffer_atr*atr:r[30]=1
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



@njit(cache=True)
def matched(tapes,ev,filt,cfg,first,last,mode,cap,buf,lo,hi):
    records=np.zeros((len(ev),43))
    codes=np.zeros(len(ev),np.int16)
    for j in range(len(ev)):
        k=int(ev[j,0])+int(cfg[12])
        if k>=last:
            codes[j]=17;continue
        l,b,r=simulate(tapes,ev[j:j+1],filt,cfg,k,min(k+int(cfg[17]),last),mode,cap,buf,lo,hi)
        codes[j]=r[0]
        if len(l):
            records[j]=l[0]
            records[j,32]=j
    return records[codes==0],codes

