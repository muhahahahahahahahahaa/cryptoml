"""Causal volume research. Prices in quote units, volumes in base asset units."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from numba import njit
from analysis.market_structure import StructureConfig
from analysis.candlestick import STEPS

COLUMNS = tuple("""vp_poc vp_vah vp_val vp_hvn_above vp_hvn_below vp_lvn_above vp_lvn_below
distance_poc distance_vah distance_val inside_value_area value_area_width
cvd cvd_change_5 cvd_change_20 cvd_slope_20 delta_ratio delta_zscore
bullish_cvd_divergence bearish_cvd_divergence cumulative_buy_volume cumulative_sell_volume
relative_volume_50 volume_zscore_20 volume_zscore_50 volume_spike volume_exhaustion
volume_acceleration volume_momentum volume_percentile trade_count_ratio average_trade_size
bullish_volume_divergence bearish_volume_divergence buying_absorption_proxy selling_absorption_proxy
accumulation_distribution chaikin_oscillator price_volume_trend volume_breakout_confirmation""".split())
BINARY = (10,18,19,25,26,32,33,34,35,39)
FIELDS = """open_time close_time open high low close volume taker_buy_volume number_of_trades
volume_delta swing_high swing_low last_swing_high last_swing_low bullish_bos bearish_bos
volume_ratio buy_pressure sell_pressure obv""".split()
RIGHT = StructureConfig().right_bars


@dataclass(frozen=True)
class VolumeConfig:
    research_version: str = "v2"
    profile_window_minutes: int = 1440
    profile_bins: int = 64
    value_area_fraction: float = .70
    volume_short_window: int = 20
    volume_long_window: int = 50
    volume_percentile_window: int = 100
    volume_spike_zscore: float = 2.
    delta_zscore_window: int = 20

    def __post_init__(self):
        lengths = (self.profile_window_minutes,self.profile_bins,self.volume_short_window,
                   self.volume_long_window,self.volume_percentile_window,self.delta_zscore_window)
        if (self.research_version!="v2" or any(type(k)!=int or k<2 for k in lengths)
                or not 0<self.value_area_fraction<=1 or not np.isfinite(self.volume_spike_zscore)
                or self.volume_spike_zscore<0):
            raise ValueError("Expected verified v2 and valid volume parameters")


@njit(cache=True)
def allocate(low,high,vol,bins):
    floor,top = low.min(),high.max()
    width = (top-floor)/bins
    hist = np.zeros(bins)
    total = 0.
    for i in range(len(vol)):
        v = vol[i]
        if v==0:
            continue
        total += v
        a,b = low[i],high[i]
        left = min(bins-1,int((a-floor)/width)) if width else 0
        right = min(bins-1,int((b-floor)/width)) if width else 0
        if left==right:
            hist[left] += v
        else:
            for k in range(left,right+1):
                start = floor+k*width
                stop = top if k==bins-1 else floor+(k+1)*width
                hist[k] += v*(max(0.,min(stop,b)-max(start,a))/(b-a))
    return hist,floor,width,total


@njit(cache=True)
def levels(hist,base,width,price,fraction):
    out = np.full(12,np.nan)
    total = hist.sum()
    if total<=0:
        return out
    p = np.argmax(hist)
    a = b = p
    mass = hist[p]
    while mass<fraction*total and (a>0 or b<len(hist)-1):
        if b==len(hist)-1 or (a>0 and hist[a-1]>=hist[b+1]):
            a -= 1
            mass += hist[a]
        else:
            b += 1
            mass += hist[b]
    out[0],out[1],out[2] = base+(p+.5)*width,base+(b+1)*width,base+a*width
    for k in range(1,len(hist)-1):
        center = base+(k+.5)*width
        if center==price or width==0:
            continue
        if hist[k]>hist[k-1] and hist[k]>=hist[k+1] and hist[k]>=total/len(hist):
            j = 3
        elif hist[k]<hist[k-1] and hist[k]<=hist[k+1] and hist[k]<=total/len(hist):
            j = 5
        else:
            continue
        if center<price:
            j += 1
        if np.isnan(out[j]) or abs(center-price)<abs(out[j]-price):
            out[j] = center
    for k in range(3):
        out[7+k] = 100*(price-out[k])/price
    out[10] = 1. if out[2]<=price<=out[1] else 0.
    out[11] = out[1]-out[2]
    return out


@njit(cache=True)
def profiles(minute,ends,close,valid,window,bins,fraction):
    out = np.full((len(ends),12),np.nan)
    errors = np.full((len(ends),2),np.nan)
    times,low,high,vol,seg = minute
    for i in range(len(ends)):
        if not valid[i]:
            continue
        j = np.searchsorted(times,ends[i],side="right")
        a = j-window
        if (a<0 or times[j-1]!=ends[i] or times[a]!=ends[i]-(window-1)*60000
                or seg[a]<0 or seg[a]!=seg[j-1]):
            continue
        hist,base,width,total = allocate(low[a:j],high[a:j],vol[a:j],bins)
        error = abs(total-hist.sum())
        if error>1e-8+total*1e-10:
            raise ValueError("Profile volume mismatch")
        errors[i,0],errors[i,1] = error,error/total if total else 0.
        out[i] = levels(hist,base,width,close[i],fraction)
    return out,errors


def minute_index(frame,quality):
    check_keys(frame,quality)
    end = frame.close_time.to_numpy()
    seg = quality.segment.to_numpy()
    valid = quality.valid.to_numpy()
    if np.any(np.diff(end)<0):
        raise ValueError("Unordered minute feed")
    # Also defend against missing rows in an externally supplied index.
    good = valid & ~quality.incomplete.to_numpy() & (end-frame.open_time.to_numpy()==59999)
    data = frame[["high","low","volume"]].to_numpy(float)
    if (not np.isfinite(data[good]).all() or np.any(good & ((data[:,0]<data[:,1])|(data[:,1]<=0)|(data[:,2]<0)))):
        raise ValueError("Invalid minute data")
    breaks = np.r_[True,(np.diff(end)!=60000)|(np.diff(seg)!=0)|~good[:-1]]
    ids = np.where(good,np.cumsum(breaks),-1)
    return np.ascontiguousarray([end,frame.low,frame.high,frame.volume,ids],dtype=np.float64)


def check_keys(f,q):
    for k in ("open_time","close_time"):
        if not np.array_equal(f[k].to_numpy(),q[k].to_numpy()):
            raise ValueError("V2 quality alignment")
    if not np.array_equal(q.valid.to_numpy(),q.segment.to_numpy()>0):
        raise ValueError("V2 segment mismatch")


@njit(cache=True)
def zscore(r,col,j,n,value):
    mean = 0.
    for k in range(1,n+1):
        mean += (r[j-k,col]-mean)/k
    var = 0.
    for k in range(1,n+1):
        var += (r[j-k,col]-mean)**2
    return (value-mean)/np.sqrt(var/n) if var>0 else np.nan


@njit(cache=True)
def dynamics(x,seg,step,r,s,piv,short,long,rank,dw,threshold,right):
    y = np.full((len(x),40),np.nan)
    for i in range(len(x)):
        t,end,o,h,l,c,v,b,n,delta,sh,sl,ph,pl,bos_up,bos_down,ratio,bp,sp,obv = x[i]
        if seg[i]<0:
            s[0] = 0
            continue
        if (s[0]==0 or s[1]!=seg[i] or s[2]+1!=t):
            s[:] = 0
            piv[:] = np.nan
        s[0] += 1
        s[1],s[2] = seg[i],end
        count = int(s[0])
        j = count%len(r)
        a = y[i]
        if not (0<=b<=v and np.isfinite(delta) and abs(delta-(b-(v-b)))<=1e-10*v+1e-10):
            raise ValueError("Base-unit delta mismatch")
        s[3] += delta
        s[4] += b
        s[5] += v-b
        a[12],a[20],a[21] = s[3],s[4],s[5]
        r[j,0],r[j,1],r[j,2],r[j,3],r[j,4] = v,delta,n,c,s[3]
        r[j,5],r[j,6] = h,l
        if count>5:
            a[13] = s[3]-r[j-5,4]
        if count>20:
            a[14] = s[3]-r[j-20,4]
        if count>=20:
            a[15] = sum_slope(r,j)
        if v>0:
            a[16] = delta/v
            if abs(bp-b/v)>1e-10 or abs(sp-(1-b/v))>1e-10 or not np.isfinite(bp+sp):
                raise ValueError("Pressure mismatch")
        if count>dw:
            a[17] = zscore(r,1,j,dw,delta)
        for side in range(2):
            flag = sh if side==0 else sl
            if not np.isfinite(flag):
                piv[side,:] = np.nan
            elif flag==1 and count>right:
                price = ph if side==0 else pl
                if price!=r[j-right,5+side]:
                    raise ValueError("Pivot origin mismatch")
                cv,vol = r[j-right,4],r[j-right,0]
                if np.isfinite(piv[side,0]):
                    sign = 1 if side==0 else -1
                    extreme = sign*(price-piv[side,0])>0
                    a[19-side] = int(extreme and sign*(cv-piv[side,1])<0)
                    a[33-side] = int(extreme and vol<piv[side,2])
                piv[side,0],piv[side,1],piv[side,2] = price,cv,vol
            elif np.isfinite(piv[side,0]):
                a[19-side] = a[33-side] = 0.
        if count>long:
            ref = 0.
            for k in range(1,long+1):
                ref += r[j-k,0]
            if ref>0:
                a[22] = long*v/ref
            a[24] = zscore(r,0,j,long,v)
        if count>short:
            a[23] = zscore(r,0,j,short,v)
            trades = 0.
            for k in range(1,short+1):
                trades += r[j-k,2]
            if trades>0:
                a[30] = short*n/trades
            if np.isfinite(a[23]):
                spike = a[23]>=threshold
                a[25] = int(spike)
                response = (c-o)/(h-l) if h>l else 0.
                a[26] = int(spike and abs(response)<=.2)
                if v>0:
                    a[34] = int(spike and a[16]<=-.4 and response>=-.1)
                    a[35] = int(spike and a[16]>=.4 and response<=.1)
                    if np.isfinite(bos_up+bos_down):
                        a[39] = int(spike and ((bos_up==1 and delta>0) or (bos_down==1 and delta<0)))
        if count>=3:
            a[27] = v-2*r[j-1,0]+r[j-2,0]
        if count>1:
            a[28] = v-r[j-1,0]
            s[9] += v*(c/r[j-1,3]-1)
            s[10] += np.sign(c-r[j-1,3])*v
        if abs(obv-s[10])>1e-6+abs(obv)*1e-10 or not np.isfinite(obv):
            raise ValueError("OBV mismatch")
        if count>20:
            total = 0.
            for k in range(1,21):
                total += r[j-k,0]
            if total>0 and (not np.isfinite(ratio) or abs(ratio-20*v/total)>1e-9*(1+ratio)):
                raise ValueError("Volume ratio mismatch")
        if count>rank:
            smaller = 0.
            for k in range(1,rank+1):
                smaller += 1. if r[j-k,0]<v else (.5 if r[j-k,0]==v else 0.)
            a[29] = 100*smaller/rank
        if n>0:
            a[31] = v/n
        s[6] += v*(2*c-h-l)/(h-l) if h>l else 0.
        a[36],a[38] = s[6],s[9]
        s[7] = s[6] if count==1 else s[7]+.5*(s[6]-s[7])
        s[8] = s[6] if count==1 else s[8]+2/11*(s[6]-s[8])
        if count>=10:
            a[37] = s[7]-s[8]
    return y


@njit(cache=True)
def sum_slope(r,j):
    result = 0.
    for k in range(20):
        result += (9.5-k)*(r[j-k,4]-r[j,4])
    return result/665.


class VolumeStream:
    def __init__(self,symbol,tf,config=VolumeConfig(),*,market="spot"):
        if market!="spot" or tf not in ("15m","30m","1h","4h"):
            raise ValueError("Only verified Spot research intervals")
        self.symbol,self.tf,self.cfg = symbol,tf,config
        self.ring = np.zeros((1+max(20,config.volume_long_window,config.volume_short_window,
            config.volume_percentile_window,config.delta_zscore_window),7))
        self.state = np.zeros(11)
        self.pivots = np.full((2,3),np.nan)
        self.last = None

    def update(self,f,q,minute):
        check_keys(f,q)
        for k,v in (("market","spot"),("symbol",self.symbol),("timeframe",self.tf)):
            if k in f and not f[k].eq(v).fillna(False).all():
                raise ValueError("Instrument mismatch")
        cfg = self.cfg
        valid = (q.valid&~q.incomplete).to_numpy()
        raw = f[FIELDS[:10]+["obv"]].to_numpy(float,na_value=np.nan)
        if not np.isfinite(raw[valid]).all():
            raise ValueError("Non-finite valid input")
        if np.any(valid & (f.close_time-f.open_time+1!=STEPS[self.tf]).to_numpy()):
            raise ValueError("Invalid bar duration")
        if self.last is not None and f.open_time.iloc[0]<=self.last and valid[0]:
            raise ValueError("Replay or out-of-order update")
        prof,errors = profiles(minute,f.close_time.to_numpy(),f.close.to_numpy(),valid,
            cfg.profile_window_minutes,cfg.profile_bins,cfg.value_area_fraction)
        values = dynamics(f[FIELDS].to_numpy(dtype=float,na_value=np.nan),np.where(valid,q.segment,-1),
            STEPS[self.tf],self.ring,self.state,self.pivots,cfg.volume_short_window,
            cfg.volume_long_window,cfg.volume_percentile_window,cfg.delta_zscore_window,cfg.volume_spike_zscore,RIGHT)
        self.last = f.open_time.iloc[-1]
        values[:,:12] = prof
        if np.isinf(values).any():
            raise ValueError("Non-finite output")
        return pd.DataFrame({k:pd.array(values[:,i],dtype="Int8") if i in BINARY else values[:,i]
                             for i,k in enumerate(COLUMNS)},index=f.index),errors



