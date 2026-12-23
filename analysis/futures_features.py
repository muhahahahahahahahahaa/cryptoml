"""Independent USD-M technical and auxiliary features. All times in UTC ms."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from numba import njit
from analysis import advanced_volume as av

BAR = 900000
HOUR = 3600000
FIELDS = tuple("""oi oi_value oi_change_1 oi_change_4 oi_change_16 oi_change_96 oi_zscore_20
oi_zscore_96 oi_momentum oi_acceleration oi_volume_ratio price_oi_regime
funding_rate funding_change funding_mean_3 funding_mean_9 funding_zscore funding_percentile
funding_cumulative_24h funding_age_minutes global_long_short_ratio global_ls_change global_ls_zscore
top_account_ratio top_account_change top_position_ratio top_position_change top_vs_global_divergence
position_account_divergence long_short_imbalance basis_absolute basis_percent basis_change
basis_zscore basis_percentile mark_price index_price mark_index_spread mark_index_spread_percent
premium_index premium_change premium_zscore taker_buy_sell_ratio taker_ratio_change taker_ratio_zscore
spot_futures_return_diff spot_futures_volume_ratio spot_futures_cvd_divergence
spot_futures_correlation spot_futures_volatility_ratio""".split())
METRICS = dict(oi="open_interest",oi_value="open_interest_value",global_ls="global_accounts",
               top_account="top_accounts",top_position="top_positions",taker="taker_ratio")


@dataclass(frozen=True)
class Config:
    oi_short_window: int = 20
    oi_long_window: int = 96
    funding_zscore_events: int = 30
    funding_percentile_events: int = 90
    ratio_window: int = 96
    basis_window: int = 96
    premium_window: int = 96
    correlation_window: int = 96
    volatility_window: int = 96
    cvd_comparison_window: int = 20
    funding_max_hours: int = 12

    def __post_init__(self):
        if any(type(n)!=int or n<2 for n in vars(self).values()):
            raise ValueError("Window sizes must be integers >= 2")


class FuturesVolume:
    """Same Numba kernels as VolumeStream. No Spot feed or Spot state."""
    def __init__(self,cfg=av.VolumeConfig()):
        self.cfg = cfg
        self.ring = np.zeros((1+max(20,cfg.volume_long_window,cfg.volume_short_window,
            cfg.volume_percentile_window,cfg.delta_zscore_window),7))
        self.state = np.zeros(11)
        self.pivots = np.full((2,3),np.nan)

    def update(self,f,q,minute):
        av.check_keys(f,q)
        cfg = self.cfg
        valid = (q.valid&~q.incomplete).to_numpy()
        x = f[av.FIELDS].to_numpy(dtype=float,na_value=np.nan)
        if not np.isfinite(x[valid,:10]).all():
            raise ValueError("Invalid Futures inputs")
        out = av.dynamics(x,np.where(valid,q.segment,-1),BAR,self.ring,self.state,self.pivots,
            cfg.volume_short_window,cfg.volume_long_window,cfg.volume_percentile_window,
            cfg.delta_zscore_window,cfg.volume_spike_zscore,av.RIGHT)
        out[:,:12],errors = av.profiles(minute,f.close_time.to_numpy(),f.close.to_numpy(),valid,
            cfg.profile_window_minutes,cfg.profile_bins,cfg.value_area_fraction)
        return pd.DataFrame({k:pd.array(out[:,j],dtype="Int8") if j in av.BINARY else out[:,j]
                             for j,k in enumerate(av.COLUMNS)},index=f.index),errors


def normalize(price,quantity,multiplier):
    if multiplier not in (1,1000):
        raise ValueError("Unknown contract unit")
    return price/multiplier,quantity*multiplier


def divide(a,b):
    x,y = np.broadcast_arrays(np.asarray(a,float),np.asarray(b,float))
    return np.divide(x,y,out=np.full(x.shape,np.nan),where=np.isfinite(y)&(y!=0))


def runs(valid,breaks):
    pos = np.arange(len(valid))
    return np.where(valid,pos-np.maximum.accumulate(np.where(breaks|~valid|~np.r_[False,valid[:-1]],pos,0))+1,0)


def lag(x,n,run):
    out = np.full(len(x),np.nan)
    out[n:] = x[:-n]
    out[run<=n] = np.nan
    return out


@njit(cache=True)
def reference(x,run,n):
    z = np.full(len(x),np.nan)
    rank = z.copy()
    for i in range(n,len(x)):
        if run[i]<=n:
            continue
        mean = var = smaller = 0.
        for j in range(n):
            v = x[i-1-j]
            delta = v-mean
            mean += delta/(j+1)
            var += delta*(v-mean)
            smaller += 1. if v<x[i] else (.5 if v==x[i] else 0.)
        if var>0:
            z[i] = (x[i]-mean)/np.sqrt(var/n)
        rank[i] = smaller*100/n
    return z,rank


@njit(cache=True)
def rolling_pair(f,s,run,n):
    corr = np.full(len(f),np.nan)
    vol = corr.copy()
    for i in range(n,len(f)):
        if run[i]<=n:
            continue
        a = b = 0.
        for k in range(n):
            a += (f[i-k]-a)/(k+1)
            b += (s[i-k]-b)/(k+1)
        v = w = cross = 0.
        for k in range(n):
            x,y = f[i-k]-a,s[i-k]-b
            v += x*x
            w += y*y
            cross += x*y
        if w>0:
            vol[i] = np.sqrt(v/w)
            if v>0:
                corr[i] = min(1.,max(-1.,cross/np.sqrt(v*w)))
    return corr,vol


def attach(audit,source,name,columns,step,delay):
    """Require exact expected observation, causal release, and valid per-column history."""
    d = audit["decision_ms"]
    if source.empty:
        source = pd.DataFrame(columns=["event_time","available_time",*columns.values()])
    t = source.event_time.to_numpy(np.int64)
    available = source.available_time.to_numpy(np.int64)
    if np.any(np.diff(t)<=0) or (available<t).any():
        raise ValueError("Unordered or impossible source times")
    expected = d-delay
    idx = np.searchsorted(t,expected,side="right")-1
    time = np.r_[t,-1][idx]
    release = np.r_[available,-1][idx]
    matched = (idx>=0)&(time==expected)&(release<=d)
    audit[name+"_event_ms"] = np.where(matched,time,-1)
    audit[name+"_available_ms"] = np.where(matched,release,-1)
    audit[name+"_stale"] = (idx>=0)&~matched
    for k,col in columns.items():
        values = source[col].to_numpy(float,na_value=np.nan)
        good = np.isfinite(values)
        if name=="metrics":
            good &= values>=0
        native = np.cumsum(~good|np.r_[True,np.diff(t)!=step]) if len(t) else np.array([],dtype=int)
        if "segment" in source:
            native += np.cumsum(np.r_[False,np.diff(source.segment.to_numpy())!=0]) if len(t) else 0
        audit[k] = np.where(matched&np.r_[good,False][idx],np.r_[values,np.nan][idx],np.nan)
        audit[k+"_id"] = np.where(np.isfinite(audit[k]),np.r_[native,-1][idx],-1)


def funding(d,events,cfg):
    ev = events.drop_duplicates("event_time",keep="first").sort_values("event_time")
    t = ev.event_time.to_numpy(np.int64)
    a = ev.available_time.to_numpy(np.int64)
    x = ev.funding_rate.to_numpy(float)
    if np.any(a<t) or np.any(np.diff(a)<0) or not np.isfinite(x).all():
        raise ValueError("Invalid settlement feed")
    # A recorded interval applies to the elapsed period ending at that event.
    hours = ev.funding_interval_hours.to_numpy(float) if "funding_interval_hours" in ev else np.full(len(t),np.nan)
    dt = np.diff(t)
    boundary = np.r_[True,np.where(np.isfinite(hours[1:]),np.abs(dt-hours[1:]*HOUR)>60000,
                                     dt>cfg.funding_max_hours*HOUR)]
    run = runs(np.ones(len(t),bool),boundary) if len(t) else np.array([],int)
    z = reference(x,run,cfg.funding_zscore_events)[0]
    rank = reference(x,run,cfg.funding_percentile_events)[1]
    def mean(n):
        return np.where(run>=n,pd.Series(x).rolling(n).mean(),np.nan)
    idx = np.searchsorted(a,d,side="right")-1
    latest = np.r_[t,-1][idx]
    age = d-latest
    ok = (idx>=0)&(age>=0)&(age<=cfg.funding_max_hours*HOUR)
    start = np.searchsorted(t,d-24*HOUR,side="right")
    prefix = np.r_[0.,np.cumsum(x)]
    first = np.r_[t,-1][idx-np.r_[run,0][idx]+1]
    total = np.where(ok&(idx>=start)&(first<=d-24*HOUR),prefix[idx+1]-prefix[start],np.nan)
    result = dict(funding_event_ms=np.where(ok,latest,-1),funding_available_ms=np.where(ok,np.r_[a,-1][idx],-1),
                  funding_stale=(idx>=0)&~ok,funding_age_minutes=np.where(ok,age/60000,np.nan),
                  funding_cumulative_24h=total)
    for key,arr in zip(FIELDS[12:18],(x,x-lag(x,1,run),mean(3),mean(9),z,rank)):
        result[key] = np.where(ok,np.r_[arr,np.nan][idx],np.nan)
    return result


@njit(cache=True)
def trailing_sum(x,n):
    result = np.full(len(x),np.nan)
    for i in range(n-1,len(x)):
        v = 0.
        for j in range(n):
            v += x[i-j]
        result[i] = v
    return result


def calculate(a,cfg=Config()):
    """Only aligned data and trailing rows. No dependence on a future block."""
    d = a["decision_ms"]
    price = a["native_close"]
    base = np.r_[True,np.diff(d)!=BAR]|np.r_[True,np.diff(a["segment"])!=0]
    def history(*keys):
        valid = np.ones(len(d),bool)
        breaks = base.copy()
        for k in keys:
            valid &= np.isfinite(a[k])
            breaks |= np.r_[True,np.diff(a[k+"_id"])!=0]
        return runs(valid,breaks)
    oi = a["oi"]
    r = history("oi")
    out = {"oi":oi,"oi_value":a["oi_value"]}
    for n in (1,4,16,96):
        prior = lag(oi,n,r)
        out["oi_change_"+str(n)] = 100*divide(oi-prior,prior)
    for n,k in ((cfg.oi_short_window,"oi_zscore_20"),(cfg.oi_long_window,"oi_zscore_96")):
        out[k] = reference(oi,r,n)[0]
    diff = oi-lag(oi,1,r)
    out["oi_momentum"] = diff
    out["oi_acceleration"] = diff-lag(diff,1,r)
    out["oi_volume_ratio"] = divide(oi,a["native_volume"])
    pc = np.sign(price-lag(price,1,r))
    out["price_oi_regime"] = pc*(1.5-.5*np.sign(diff))
    out["price_oi_regime"][diff==0] = 0.
    for k in FIELDS[12:20]:
        out[k] = a[k]
    for k,target in (("global_ls","global_long_short_ratio"),("top_account","top_account_ratio"),
                     ("top_position","top_position_ratio"),("taker","taker_buy_sell_ratio")):
        v = a[k]
        out[target] = v
        r = history(k)
        out[k+("_ratio_change" if k=="taker" else "_change")] = v-lag(v,1,r)
        if k in ("global_ls","taker"):
            out["global_ls_zscore" if k=="global_ls" else "taker_ratio_zscore"] = reference(v,r,cfg.ratio_window)[0]
    g = a["global_ls"]
    out["long_short_imbalance"] = divide(g-1,g+1)
    out["top_vs_global_divergence"] = a["top_account"]-g
    out["position_account_divergence"] = a["top_position"]-a["top_account"]
    spot = a["spot_close"]
    r = history("spot_close")
    norm,qty = normalize(price,a["native_volume"],a["multiplier"][0])
    out["basis_absolute"] = norm-spot
    b = out["basis_percent"] = 100*divide(norm-spot,spot)
    out["basis_change"] = b-lag(b,1,r)
    out["basis_zscore"],out["basis_percentile"] = reference(b,r,cfg.basis_window)
    mark = out["mark_price"] = a["mark"]/a["multiplier"]
    index = out["index_price"] = a["index"]/a["multiplier"]
    out["mark_index_spread"] = mark-index
    out["mark_index_spread_percent"] = 100*divide(mark-index,index)
    prem = out["premium_index"] = a["premium"]
    rp = history("premium")
    out["premium_change"] = prem-lag(prem,1,rp)
    out["premium_zscore"] = reference(prem,rp,cfg.premium_window)[0]
    fr = divide(norm,lag(norm,1,r))-1
    sr = divide(spot,lag(spot,1,r))-1
    out["spot_futures_return_diff"] = fr-sr
    out["spot_futures_volume_ratio"] = divide(a["quote"],a["spot_quote"])
    n = cfg.cvd_comparison_window
    def flow(delta,volume):
        # Trailing sum of actual increments, independent of initial CVD.
        return divide(trailing_sum(delta,n),trailing_sum(volume,n))
    cv = flow(a["delta"]*a["multiplier"],qty)-flow(a["spot_delta"],a["spot_volume"])
    out["spot_futures_cvd_divergence"] = np.where(history("spot_delta","spot_volume")>=n,cv,np.nan)
    pair = rolling_pair(fr,sr,r,cfg.correlation_window)
    out["spot_futures_correlation"] = pair[0]
    out["spot_futures_volatility_ratio"] = (pair if cfg.correlation_window==cfg.volatility_window else
                                          rolling_pair(fr,sr,r,cfg.volatility_window))[1]
    result = pd.DataFrame(out,columns=FIELDS)
    if set(out)!=set(FIELDS) or np.isinf(result.to_numpy()).any():
        raise ValueError("Invalid enriched features")
    return result


class EnrichmentStream:
    def __init__(self,cfg=Config()):
        self.cfg = cfg
        self.overlap = max(96,*vars(cfg).values())+2
        self.tail = {}

    def update(self,aligned):
        joined = {k:np.concatenate((self.tail[k],v)) if self.tail else np.asarray(v) for k,v in aligned.items()}
        if np.any(np.diff(joined["decision_ms"])<=0):
            raise ValueError("Out-of-order decision")
        out = calculate(joined,self.cfg)
        self.tail = {k:v[-self.overlap:].copy() for k,v in joined.items()}
        return out.tail(len(aligned["decision_ms"])).reset_index(drop=True)

