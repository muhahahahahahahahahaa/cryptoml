"""Causal v2 Spot/Futures quality gate and bounded indicator state."""
import numpy as np
import pandas as pd
from numba import njit
from analysis.candlestick import STEPS, DAY, PatternStream
from analysis.market_structure import StructureStream
from analysis.support_resistance import SRStream

RAW = "open_time open high low close volume close_time quote_asset_volume number_of_trades taker_buy_volume".split()
NAMES = """sma_20 ema_20 rsi_14 macd macd_signal macd_hist bb_middle bb_upper bb_lower atr_14
vwap_20 obv adx_14 stoch_k stoch_d ema_50 ema_100 ema_200 supertrend supertrend_direction
ichimoku_tenkan ichimoku_kijun ichimoku_span_a ichimoku_span_b mfi_14 cmf_20 cci_20 volume_delta
return_1 return_5 body_size upper_wick lower_wick volume_ratio buy_pressure sell_pressure
distance_ema_200 atr_percent historical_volatility_20""".split()


class Gate:
    def __init__(self,symbol,tf,cutoff,policy="continuity",market="spot",minutes=None):
        if policy not in ("strict","continuity") or market not in ("spot","usdm"):
            raise ValueError("Unsupported policy or market")
        self.symbol,self.tf,self.market,self.policy = symbol,tf,market,policy
        self.cutoff,self.minutes = cutoff,minutes
        self.last = self.expected = None
        self.good = False
        self.segment = 0
        self.seen = []
        self.buckets = []

    def update(self,f):
        for k,v in (("symbol",self.symbol),("market",self.market),("venue","binance"),("timeframe",self.tf)):
            if k in f and not f[k].eq(v).fillna(False).all():
                raise ValueError("Feed identity mismatch")
        x = f[RAW].to_numpy(dtype=float,na_value=np.nan)
        t,o,h,l,c,v,end,q,n,b = x.T
        first = self.last is None
        prev = np.r_[np.nan if first else self.last,t[:-1]]
        if self.tf=="1M":
            dt = pd.to_datetime(t,unit="ms",utc=True,errors="coerce")
            grid = dt.is_month_start & (t%DAY==0)
            following = (dt+pd.offsets.MonthBegin(1)).as_unit("ms").asi8.astype(float)
        else:
            step = STEPS[self.tf]
            grid = (t-(4*DAY if self.tf=="1w" else 0))%step==0
            following = t+step
        expected = np.r_[np.nan if first else self.expected,following[:-1]]
        def duplicates(values,seen):
            a = pd.Series(values)
            repeated = a.duplicated().to_numpy()
            for chunk in seen:
                if chunk.size and chunk[-1]>=values.min():
                    mask = values<=chunk[-1]
                    repeated[mask] |= np.isin(values[mask],chunk)
            seen.append(np.unique(values[np.isfinite(values)]))
            return repeated
        dup = duplicates(t,self.seen)
        repeated = duplicates(t//60000,self.buckets)
        flat = h==l
        flags = dict(off_grid=~grid|(t<0),invalid_close=end!=following-1,duplicate=dup,
            repeated_minute=repeated,non_increasing=t<=prev,invalid_ohlc=(l<=0)|(h<np.maximum(o,c))|(l>np.minimum(o,c)),
            negative_volume=(v<0)|(q<0),impossible_taker=(b<0)|(b>v),
            inconsistent_trades=(n<0)|(n%1!=0)|((n==0)!=(v==0))|((v==0)!=(q==0))|((v==0)&~flat),
            non_finite=~np.isfinite(x).all(axis=1),unclosed=end>=self.cutoff)
        if self.minutes is not None:
            left,right = np.searchsorted(self.minutes,[t,following])
            flags["incomplete"] = (right-left)!=(following-t)/60000
        else:
            flags["incomplete"] = np.zeros(len(f),bool)
        corrupt = np.logical_or.reduce(list(flags.values()))
        valid = ~corrupt & (~flat if self.policy=="strict" else True)
        boundary = (t!=expected)|~np.r_[self.good,valid[:-1]]
        ids = self.segment+np.cumsum(valid&boundary)
        self.segment = int(ids[-1])
        self.good,self.last,self.expected = valid[-1],t[-1],following[-1]
        return pd.DataFrame(dict(open_time=f.open_time,close_time=f.close_time,**flags,
            missing_interval=t>expected,flat_positive=flat&(v>0),flat_zero=flat&(v==0),
            valid_flat=flat&~corrupt,normal=~flat&~corrupt,valid=valid,
            segment=np.where(valid,ids,-1),restart=valid&boundary),index=f.index)


@njit(cache=True)
def smooth(state,j,value,period,count,alpha):
    if count<=period:
        state[j] += (value-state[j])/count
    else:
        state[j] += alpha*(value-state[j])
    return state[j]


@njit(cache=True)
def kernel(x,valid,restart,r,s):
    out = np.full((len(x),39),np.nan)
    for i in range(len(x)):
        if not valid[i]:
            continue
        if restart[i]:
            s[:] = 0.
        s[0] += 1
        k = int(s[0])
        j = k%80
        o,h,l,c,v,q,b = x[i]
        prev = r[j-1,2] if k>1 else c
        delta = c-prev
        typ = (h+l+c)/3
        tr = max(h-l,abs(h-prev),abs(l-prev))
        a = out[i]
        r[j,0],r[j,1],r[j,2],r[j,3],r[j,4],r[j,5] = h,l,c,v,q,typ
        r[j,6] = (2*c-h-l)/(h-l)*v if h>l else 0.
        r[j,7] = np.log(c)-np.log(prev)
        r[j,8] = typ*v*np.sign(typ-r[j-1,5]) if k>1 else 0.
        a[27],a[30],a[31],a[32] = 2*b-v,abs(c-o),h-max(o,c),min(o,c)-l
        if v>0:
            a[34],a[35] = b/v,1-b/v
        if k>1:
            a[28] = c/prev-1
        if k>5:
            a[29] = c/r[j-5,2]-1
        s[1] += np.sign(delta)*v
        a[11] = s[1]
        for idx,period,col in ((2,20,1),(3,50,15),(4,100,16),(5,200,17),(6,12,3),(7,26,3)):
            s[idx] = c if k==1 else s[idx]+2/(period+1)*(c-s[idx])
            if k>=period and idx<6:
                a[col] = s[idx]
        if k>=200:
            a[36] = 100*(c/s[5]-1)
        if k>=26:
            a[3] = s[6]-s[7]
            s[8] = a[3] if k==26 else s[8]+.2*(a[3]-s[8])
            if k>=34:
                a[4],a[5] = s[8],a[3]-s[8]
        atr = smooth(s,9,tr,14,k,1/14)
        if k>=14:
            a[9],a[37] = atr,100*atr/c
        short = smooth(s,10,tr,10,k,.1)
        if k>=10:
            top,bottom = (h+l)/2+3*short,(h+l)/2-3*short
            if k==10:
                s[11],s[12],s[13] = top,bottom,-1.
            else:
                if top<s[11] or prev>s[11]:
                    s[11] = top
                if bottom>s[12] or prev<s[12]:
                    s[12] = bottom
                if s[13]<0 and c>s[11]:
                    s[13] = 1
                elif s[13]>0 and c<s[12]:
                    s[13] = -1
            a[18],a[19] = (s[12] if s[13]>0 else s[11]),s[13]
        if k>1:
            gain = smooth(s,14,max(delta,0.),14,k-1,1/14)
            loss = smooth(s,15,max(-delta,0.),14,k-1,1/14)
            up,down = h-r[j-1,0],r[j-1,1]-l
            plus = smooth(s,16,up if up>max(0.,down) else 0.,14,k-1,1/14)
            minus = smooth(s,17,down if down>max(0.,up) else 0.,14,k-1,1/14)
            if k>=15:
                a[2] = 100*gain/(gain+loss) if gain+loss else 50.
                dx = 100*abs(plus-minus)/(plus+minus) if plus+minus else 0.
                adx = smooth(s,18,dx,14,k-14,1/14)
                if k>=28:
                    a[12] = adx
        high,low = h,l
        total = vol = quote = mf = money = flow = tp = logs = 0.
        r[j,9] = np.nan
        for u in range(min(k,52)):
            z = j-u
            high,low = max(high,r[z,0]),min(low,r[z,1])
            if u<14:
                money += abs(r[z,8])
                flow += max(0.,r[z,8])
            if u<20:
                total += r[z,2]
                vol += r[z,3]
                quote += r[z,4]
                tp += r[z,5]
                mf += r[z,6]
                logs += r[z,7]
            if u==8:
                a[20] = (high+low)/2
            if u==13:
                if high>low:
                    a[13] = 100*(c-low)/(high-low)
                if low==high:
                    a[13] = np.nan
                r[j,9] = a[13]
                if k>=16:
                    a[14] = (a[13]+r[j-1,9]+r[j-2,9])/3
                if k>=15 and money>0:
                    a[24] = 100*flow/money
            if u==25:
                a[21] = (high+low)/2
                r[j,10] = (a[20]+a[21])/2
            if u==51:
                r[j,11] = (high+low)/2
        if k>=52:
            a[22] = r[j-26,10]
        if k>=78:
            a[23] = r[j-26,11]
        if k>=20:
            a[0] = a[6] = total/20
            var = mad = variance = past = 0.
            for u in range(20):
                var += (r[j-u,2]-a[0])**2
                mad += abs(r[j-u,5]-tp/20)
                variance += (r[j-u,7]-logs/20)**2
                past += r[j-u-1,3]
            width = 2*np.sqrt(var/20)
            a[7],a[8] = a[0]+width,a[0]-width
            if vol>0:
                a[10],a[25] = quote/vol,mf/vol
            if mad>0 and any_different(r,j):
                a[26] = (typ-tp/20)/(.015*mad/20)
            if k>=21:
                a[38] = np.sqrt(variance/19)
                if past>0:
                    a[33] = 20*v/past
    return out


@njit(cache=True)
def any_different(r,j):
    for d in range(1,20):
        if r[j-d,5]!=r[j,5]:
            return True
    return False


class Pipeline:
    def __init__(self,symbol,tf,cutoff,policy="continuity",market="spot",minutes=None):
        self.gate = Gate(symbol,tf,cutoff,policy,market,minutes)
        self.ring,self.state = np.zeros((80,12)),np.zeros(19)
        self.pattern = PatternStream(tf,as_of_ms=cutoff)
        self.structure = StructureStream(tf,as_of_ms=cutoff)
        self.sr = SRStream(symbol,tf,market=market,as_of_ms=cutoff)

    def update(self,f):
        audit = self.gate.update(f)
        raw = f[RAW]
        arr = raw[["open","high","low","close","volume","quote_asset_volume","taker_buy_volume"]].to_numpy(float)
        values = kernel(arr,audit.valid.to_numpy(),audit.restart.to_numpy(),self.ring,self.state)
        masked = raw.copy()
        masked["volume"] = masked.volume.where(audit.valid)
        patterns = self.pattern.update(masked)
        structure = self.structure.update(masked)
        zones = self.sr.update(pd.concat([masked,structure],axis=1))
        return pd.concat([raw,pd.DataFrame(values,index=f.index,columns=NAMES),patterns,structure,zones],axis=1),audit


