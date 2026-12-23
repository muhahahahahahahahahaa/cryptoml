"""15m decision snapshots. Source availability is independent of candle open time."""
from dataclasses import dataclass
import time

import numpy as np
import pandas as pd

from analysis.candlestick import INPUTS, STEPS
from analysis.support_resistance import quality

FRAMES = ("15m","30m","1h","4h")
HIGHER = FRAMES[1:]
EVENTS = ("bullish_bos","bearish_bos","bullish_choch","bearish_choch")
FEATURES = ("market_trend","trend_strength","rsi_14","adx_14","macd_hist","atr_percent",
            "distance_ema_200","volume_ratio",*EVENTS,"support_1","resistance_1",
            "support_strength_1","resistance_strength_1","distance_support_1",
            "distance_resistance_1","near_support","near_resistance")
EXTRA = ("support_zone_width","resistance_zone_width")
SOURCE = [*INPUTS,*FEATURES,*EXTRA]
COMBINED = tuple("mtf_"+key for key in (
    "trend_score","bullish_count","bearish_count","neutral_count","trend_alignment",
    "trend_conflict","rsi_mean","adx_mean","support_confluence","resistance_confluence",
    "volume_confirmation","valid_count"))
ADDED = tuple("tf"+tf+"_"+col for tf in HIGHER for col in FEATURES)+COMBINED
INTEGERS = {"market_trend",*EVENTS,"near_support","near_resistance"}
TOTAL = 124+len(ADDED)
VERSION = 1


@dataclass(frozen=True)
class MTFConfig:
    weights: tuple = (.20,.25,.35,.20)
    latency_ms: tuple = (0,0,0,0)
    proximity_atr: float = .25
    volume_threshold: float = 1.

    def __post_init__(self):
        if (len(self.weights)!=4 or not all(np.isfinite(x) and x>=0 for x in self.weights)
                or not 0 < sum(self.weights) < np.inf):
            raise ValueError("Expected four nonnegative weights with positive sum")
        if len(self.latency_ms)!=4 or any(type(x) is not int or x<0 for x in self.latency_ms):
            raise ValueError("Latency must specify four nonnegative integer milliseconds")
        if not all(np.isfinite(x) and x>=0 for x in (self.volume_threshold,self.proximity_atr)):
            raise ValueError("Invalid threshold")


@dataclass(frozen=True)
class Feed:
    symbol: str
    timeframe: str
    frame: pd.DataFrame
    market: str = "spot"
    venue: str = "binance"

    def check(self, key, tf):
        if (self.venue,self.market,self.symbol)!=key or self.timeframe!=tf:
            raise ValueError("Wrong venue, market, symbol or timeframe")
        for name in ("venue","market","symbol","timeframe"):
            if name in self.frame and not self.frame[name].eq(getattr(self,name)).fillna(False).all():
                raise ValueError("Mixed identity: "+name)


def milliseconds(s, *, inclusive=False):
    """Convert modern UTC epochs. Round fractional receipt times upward, never early."""
    if pd.api.types.is_datetime64_any_dtype(s):
        ns = pd.to_datetime(s,utc=True).dt.as_unit("ns").astype("int64")
        return milliseconds(ns.mask(s.isna()).astype("Int64"),inclusive=inclusive)
    a = pd.to_numeric(s,errors="raise")
    if pd.api.types.is_float_dtype(a) and ((a.dropna()%1)!=0).any():
        raise ValueError("Fractional epoch")
    x = a.to_numpy(dtype=np.int64,na_value=-1)
    result = x.copy()
    seconds = (x>=10**9)&(x<10**11)
    result[seconds] = x[seconds]*1000 + (999 if inclusive else 0)
    for low,high,scale in ((10**14,10**17,1000),(10**17,2**63-1,1000000)):
        mask = (x>=low)&(x<high)
        result[mask] = (x[mask]//scale if inclusive else
                        x[mask]//scale+(x[mask]%scale!=0))
    return result


def prepare(frame, tf, cutoff, latency, previous=None):
    f = frame.reset_index(drop=True).copy(deep=False)
    f["open_time"] = milliseconds(f.open_time)
    f["close_time"] = milliseconds(f.close_time,inclusive=True)
    closed = f.close_time.to_numpy()+1
    available = closed+latency
    if "available_time" in f:
        received = milliseconds(f.available_time)
        available = np.where(received<0,np.iinfo("int64").max,np.maximum(available,received))
    reason,_ = quality(f,tf,cutoff,previous_open=previous)
    return f,closed,available,(reason==0)&(available<=cutoff)


def numeric(series):
    return series.to_numpy(dtype=float,na_value=np.nan)


def masked(values, integer=False):
    return pd.array(values,dtype="Int8") if integer else values


def combine(contexts, valid, cfg):
    def stack(name):
        x = np.column_stack([numeric(frame[name]) for frame in contexts])
        x[~np.isfinite(x)] = np.nan
        x[~valid] = np.nan
        return x

    def mean(name):
        x = stack(name)
        count = np.isfinite(x).sum(axis=1)
        return np.divide(np.nansum(x,axis=1),count,out=np.full(len(x),np.nan),where=count>0)

    trends = stack("market_trend")
    trends[~np.isin(trends,[-1,0,1])] = np.nan
    bull,bear,neutral = [(trends==v).sum(axis=1) for v in (1,-1,0)]
    count = bull+bear+neutral
    denom = (np.isfinite(trends)*cfg.weights).sum(axis=1)
    score = np.divide(np.nansum(trends*cfg.weights,axis=1),denom,
                      out=np.full(len(valid),np.nan),where=denom>0).clip(-1,1)
    def flag(values, enough=valid):
        return masked(np.where(valid & enough,values,np.nan),True)

    alignment = np.where(bull==count,1,np.where(bear==count,-1,0))
    price = numeric(contexts[0].close)
    atr = numeric(contexts[0].atr_14)
    radius = cfg.proximity_atr*atr
    def confluence(side):
        centers, widths = stack(side+"_1"), stack(side+"_zone_width")
        half = np.where(widths>=0,widths/2,0.)
        known = np.isfinite(centers)&(centers>0)
        low, high = centers-half,centers+half
        near = known & (price[:,None]>=low-radius[:,None]) & (price[:,None]<=high+radius[:,None])
        match = np.zeros(len(valid),dtype=bool)
        for i in range(4):
            for j in range(i):
                match |= (near[:,i]&near[:,j]&
                          (np.maximum(low[:,i],low[:,j])<=np.minimum(high[:,i],high[:,j])+radius))
        return flag(match,(known.sum(axis=1)>=2)&np.isfinite(atr)&(atr>0))

    volume = stack("volume_ratio")
    confirmed = (volume>=cfg.volume_threshold).sum(axis=1)>=2
    values = (score,flag(bull),flag(bear),flag(neutral),flag(alignment,count>=2),
              flag((bull>0)&(bear>0),count>=2),mean("rsi_14"),mean("adx_14"),
              confluence("support"),confluence("resistance"),
              flag(confirmed,np.isfinite(volume).sum(axis=1)>=2),flag(count))
    return dict(zip(COMBINED,values,strict=True))


class MTFStream:
    """One instrument. Projected source snapshots may be refreshed before each base block."""
    def __init__(self, symbol, sources, config=MTFConfig(), *, market="spot", venue="binance",
                 as_of_ms=None):
        self.key = venue,market,symbol
        self.config = config
        self.cutoff = as_of_ms
        self.previous_open = self.previous_end = None
        self.floor = -1
        self.previous_source = dict.fromkeys(HIGHER,-1)
        self.sources = {}
        self.set_sources(sources)

    def set_sources(self, sources):
        for tf,feed in sources.items():
            if tf not in HIGHER:
                raise ValueError(tf)
            feed.check(self.key,tf)
            if feed.frame.empty:
                self.sources.pop(tf,None)
                continue
            # The base clock enforces closure at each decision, including in streaming use.
            f,close,available,valid = prepare(feed.frame,tf,10**15,
                                             self.config.latency_ms[FRAMES.index(tf)])
            keep = valid & (available<10**15)
            order = np.flatnonzero(keep)
            order = order[np.argsort(close[order],kind="stable")]
            ends = close[order]
            if (np.diff(ends)<=0).any():
                raise ValueError("Ambiguous source close")
            self.sources[tf] = (f.iloc[order].reset_index(drop=True),ends,available[order])

    def update(self, base):
        base.check(self.key,"15m")
        cutoff = self.cutoff if self.cutoff is not None else time.time_ns()//1000000
        if base.frame.empty:
            raise ValueError("Empty base block")
        f,ends,decision,valid = prepare(base.frame,"15m",cutoff,self.config.latency_ms[0],self.previous_open)
        opens = f.open_time.to_numpy()
        prior = np.r_[self.previous_end if self.previous_end is not None else opens[0],ends[:-1]]
        gap = (opens!=prior)|~valid
        floor = np.maximum.accumulate(np.where(gap,ends+(~valid).astype(np.int64),self.floor))
        self.floor = int(floor[-1])
        self.previous_open,self.previous_end = int(opens[-1]),int(ends[-1])
        n = len(f)
        audit = dict(venue=self.key[0],market=self.key[1],symbol=self.key[2],
                     base_open_ms=opens,base_end_ms=ends,decision_ms=decision,base_valid=valid)
        columns, contexts = {},[f]
        for tf in HIGHER:
            prefix = "tf"+tf+"_"
            step = STEPS[tf]
            expected = decision//step*step
            match = np.zeros(n,bool)
            selected = np.full(n,-1,dtype=np.int64)
            observed = selected.copy()
            if tf in self.sources and len(self.sources[tf][1]):
                src,source_ends,available = self.sources[tf]
                # Exact expected calendar slot after a backward close as-of. No stale fallback.
                idx = np.searchsorted(source_ends,decision,side="right")-1
                match = (valid & (idx>=0) & (source_ends[idx]==expected) &
                         (available[idx]<=decision) & (source_ends[idx]>=floor))
                selected[match] = source_ends[idx[match]]
                observed[match] = available[idx[match]]
                context = src.reindex(np.where(match,idx,-1)).reset_index(drop=True)
            else:
                context = pd.DataFrame(np.nan,index=range(n),columns=FEATURES+EXTRA)
            contexts.append(context)
            for name in FEATURES:
                columns[prefix+name] = masked(numeric(context[name]),name in INTEGERS)
            audit[prefix+"end_ms"] = pd.arrays.IntegerArray(selected,~match)
            audit[prefix+"available_ms"] = pd.arrays.IntegerArray(observed,~match)
            audit[prefix+"new_source"] = match & (selected>np.maximum.accumulate(
                np.r_[self.previous_source[tf],selected[:-1]]))
            self.previous_source[tf] = max(self.previous_source[tf],int(selected.max()))
        columns.update(combine(contexts,valid,self.config))
        extra = pd.DataFrame(columns,index=base.frame.index)
        return pd.concat([base.frame,extra],axis=1),pd.DataFrame(audit,index=base.frame.index)


def align(base, sources, config=MTFConfig(), *, as_of_ms=None):
    return MTFStream(base.symbol,sources,config,market=base.market,venue=base.venue,
                     as_of_ms=as_of_ms).update(base)


