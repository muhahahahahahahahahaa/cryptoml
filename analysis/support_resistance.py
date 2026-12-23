"""Closed-bar support/resistance. See support_resistance.md for conventions."""
from dataclasses import asdict, dataclass
import hashlib
import json
import time

from numba import njit
import numpy as np
import pandas as pd

from analysis.candlestick import INPUTS, timestamps

VERSION = 1
SIDES = ("support", "resistance")
COLUMNS = tuple(f"{stem}_{n}" for prefix, suffix in
                (("", ""), ("", "_strength"), ("distance_", ""))
                for side in SIDES for stem in [prefix+side+suffix] for n in (1,2,3)) + (
    "support_touches", "resistance_touches", "near_support", "near_resistance",
    "support_breakdown", "resistance_breakout", "support_retest", "resistance_retest",
    "false_breakout", "false_breakdown", "support_zone_width", "resistance_zone_width")
TOTAL = 94 + len(COLUMNS)
DTYPES = {name: ("Int32" if i in (18,19) else "Int8" if 20 <= i < 28 else "float64")
          for i,name in enumerate(COLUMNS)}
REQUIRED = INPUTS + ["swing_high","swing_low","last_swing_high","last_swing_low"]
REASONS = ("valid","timestamp","non_increasing","non_finite","non_positive_price",
           "invalid_ohlc","zero_range","negative_volume","zero_volume")
EVENTS = ("support_created","resistance_created","pivot_merged","touch",
          "support_breakdown","resistance_breakout","support_retest","resistance_retest",
          "false_breakout","false_breakdown","expired","pruned")
LOG = ["open_time","close_time","zone_id","event","role","center","lower","upper",
       "created_at","touches","strength","break_time"]


@dataclass(frozen=True)
class SRConfig:
    atr_period: int = 14
    zone_half_width_atr: float = .25
    merge_distance_atr: float = .50
    breakout_buffer_atr: float = .15
    minimum_touches: int = 2
    touch_cooldown_bars: int = 5
    retest_window: int = 20
    false_breakout_window: int = 5
    max_active_zones: int = 64
    expire_bars: int = 500
    recency_bars: int = 100
    weights: tuple = (.30,.20,.15,.15,.20)

    def __post_init__(self):
        for key in ("atr_period","minimum_touches","touch_cooldown_bars","retest_window",
                    "false_breakout_window","max_active_zones","expire_bars","recency_bars"):
            if type(getattr(self,key)) is not int or getattr(self,key)<1:
                raise ValueError(key)
        numbers = (self.zone_half_width_atr,self.merge_distance_atr,self.breakout_buffer_atr,*self.weights)
        if (len(self.weights)!=5 or not all(np.isfinite(x) and x>=0 for x in numbers)
                or self.zone_half_width_atr==0 or not sum(self.weights)):
            raise ValueError("Invalid distances or strength weights")


# Dense bounded pool. A zero ID marks a free slot. Roles +1 support, -1 resistance.
(ID, ROLE, CENTER, WIDTH, CREATED, LAST, COUNT, REJECT, VOL, PIVOTS, LAST_BAR,
 TOUCH_BAR, INSIDE, BROKE, BREAK_TIME, RETEST, FLIPPED, SCORE, BIRTH) = range(19)
# Scalar recurrence state
(RUN, ATR, AVG_VOL, PREV, NEXT_ID) = range(5)


@njit(cache=True)
def _record(log, j, t, end, z, kind):
    if log.shape[0]:
        log[j,0], log[j,1], log[j,2], log[j,3] = t, end, z[ID], kind
        log[j,4], log[j,5] = z[ROLE], z[CENTER]
        log[j,6], log[j,7] = z[CENTER]-z[WIDTH], z[CENTER]+z[WIDTH]
        log[j,8], log[j,9] = z[CREATED], z[COUNT]
        log[j,10], log[j,11] = z[SCORE], z[BREAK_TIME]
        return j+1
    return j


@njit(cache=True)
def _contact(z, bar, end, close, atr, relative):
    z[COUNT] += 1
    z[LAST_BAR], z[TOUCH_BAR], z[LAST] = bar, bar, end
    rejection = max(0., z[ROLE]*(close-z[CENTER])/atr)
    z[REJECT] += (rejection/(1+rejection)-z[REJECT])/z[COUNT]
    z[VOL] += (relative/(1+relative)-z[VOL])/z[COUNT]


@njit(cache=True)
def _kernel(x, valid, reset, zones, state, params, weights, out, log):
    period, width, merge, buffer, minimum, cooldown, retest, failure, expiry, recency = params
    j = 0
    best = np.empty(6, np.int64)
    for i in range(len(x)):
        t, end, hi, lo, close, volume, high_pivot, low_pivot = x[i]
        if reset[i] or not valid[i]:
            zones.fill(0)
            state[RUN] = 0
        if not valid[i]:
            continue
        state[RUN] += 1
        bar = state[RUN]
        tr = hi-lo
        if bar == 1:
            state[ATR], state[AVG_VOL] = tr, volume
        else:
            tr = max(tr, abs(hi-state[PREV]), abs(lo-state[PREV]))
        state[PREV] = close
        relative = volume/state[AVG_VOL]
        state[ATR] += (tr-state[ATR])/min(period, bar)
        state[AVG_VOL] += (volume-state[AVG_VOL])/min(period, bar)
        atr = state[ATR]
        if bar < period:
            continue
        out[i,20:28] = 0
        # Freeze the previous boundaries for break, failure and retest decisions.
        for z in zones:
            if not z[ID]:
                continue
            if bar-z[LAST_BAR] > expiry:
                j = _record(log,j,t,end,z,10)
                z[ID] = 0
                continue
            role, center, half = z[ROLE], z[CENTER], z[WIDTH]
            hit = lo <= center+half and hi >= center-half
            signed = role*(close-center)
            eligible = z[COUNT] >= minimum
            elapsed = bar-z[BROKE]
            if eligible and signed < -half-buffer*atr:
                failed = z[BROKE] > 0 and elapsed <= failure
                if failed:
                    kind = 8 if role==1 else 9
                    z[BROKE] = 0
                    z[FLIPPED] = 1-z[FLIPPED]
                else:
                    kind = 4 if role==1 else 5
                    z[BROKE], z[BREAK_TIME] = bar, end
                    z[FLIPPED] = 1-z[FLIPPED]
                out[i,18+kind] = 1
                z[ROLE], z[RETEST] = -role, 0
                z[LAST], z[LAST_BAR], z[INSIDE] = end, bar, hit
                j = _record(log,j,t,end,z,kind)
                if failed:
                    z[BREAK_TIME] = 0
                continue
            if z[BROKE] > 0 and elapsed > max(retest,failure):
                z[BROKE], z[BREAK_TIME] = 0, 0
            if hit and not z[INSIDE] and bar-z[TOUCH_BAR] >= cooldown:
                _contact(z,bar,end,close,atr,relative)
                j = _record(log,j,t,end,z,3)
            z[INSIDE] = hit
            if (hit and z[BROKE]>0 and elapsed<=retest and not z[RETEST] and signed>half):
                kind = 6 if role==1 else 7
                z[RETEST], z[LAST], z[LAST_BAR] = 1, end, bar
                out[i,18+kind] = 1
                j = _record(log,j,t,end,z,kind)

        # Confirmations may change the geometry only after all event decisions.
        for side in range(2):
            pivot = low_pivot if side==0 else high_pivot
            if not np.isfinite(pivot) or pivot<=0:
                continue
            role = 1-2*side
            match, free, victim = -1, -1, 0
            distance = np.inf
            for k in range(len(zones)):
                z = zones[k]
                if not z[ID]:
                    if free < 0:
                        free = k
                    continue
                if (z[LAST_BAR], z[SCORE], z[ID]) < (zones[victim,LAST_BAR], zones[victim,SCORE], zones[victim,ID]):
                    victim = k
                diff = abs(z[CENTER]-pivot)
                if (z[ROLE]==role and diff<=merge*atr and
                        (diff<distance or (diff==distance and z[ID]<zones[match,ID]))):
                    match, distance = k, diff
            if match >= 0:
                z = zones[match]
                z[PIVOTS] += 1
                if not z[BROKE]:
                    z[CENTER] += (pivot-z[CENTER])/z[PIVOTS]
                    z[WIDTH] = width*atr
                if bar-z[TOUCH_BAR]>=cooldown:
                    _contact(z,bar,end,close,atr,relative)
                z[LAST_BAR], z[LAST] = bar, end
                j = _record(log,j,t,end,z,2)
            else:
                k = free if free>=0 else victim
                z = zones[k]
                if z[ID]:
                    j = _record(log,j,t,end,z,11)
                z.fill(0)
                state[NEXT_ID] += 1
                z[ID], z[ROLE], z[CENTER], z[WIDTH] = state[NEXT_ID], role, pivot, width*atr
                z[CREATED], z[BIRTH], z[PIVOTS] = end, bar, 1
                _contact(z,bar,end,close,atr,relative)
                j = _record(log,j,t,end,z,side)
            z[INSIDE] = lo<=z[CENTER]+z[WIDTH] and hi>=z[CENTER]-z[WIDTH]

        best.fill(-1)
        for k in range(len(zones)):
            z = zones[k]
            if not z[ID]:
                continue
            z[SCORE] = (weights[0]*z[COUNT]/(z[COUNT]+minimum) + weights[1]*z[REJECT] +
                        weights[2]*z[VOL] + weights[3]*recency/(recency+bar-z[LAST_BAR]) +
                        weights[4]*z[PIVOTS]/(z[PIVOTS]+1))
            if z[COUNT]<minimum or z[ROLE]*(close-z[CENTER]) < -z[WIDTH]:
                continue
            slot = 0 if z[ROLE]==1 else 3
            candidate = k
            for place in range(slot,slot+3):
                old = best[place]
                if old<0:
                    best[place] = candidate
                    break
                if ((abs(close-zones[candidate,CENTER]),zones[candidate,ID]) <
                        (abs(close-zones[old,CENTER]),zones[old,ID])):
                    best[place], candidate = candidate, old
        for rank in range(6):
            if best[rank]<0:
                continue
            z = zones[best[rank]]
            out[i,rank], out[i,rank+6] = z[CENTER], min(1.,z[SCORE])
            out[i,rank+12] = 100*(close-z[CENTER])/close
            if rank==0 or rank==3:
                side = rank//3
                out[i,18+side] = z[COUNT]
                out[i,20+side] = abs(close-z[CENTER])<=z[WIDTH]
                out[i,28+side] = 2*z[WIDTH]
    return j


def quality(frame, interval, cutoff, previous_open=None, previous_end=None):
    t, end, correct = timestamps(frame,interval,cutoff)
    o,h,l,c,v = (frame[k].to_numpy(dtype=float,na_value=np.nan) for k in INPUTS[2:])
    previous = np.r_[np.nan if previous_open is None else previous_open, t[:-1]]
    before = np.r_[np.nan if previous_end is None else previous_end, end[:-1]]
    finite = np.isfinite(o)&np.isfinite(h)&np.isfinite(l)&np.isfinite(c)&np.isfinite(v)
    reasons = np.select([~correct,t<=previous,~finite,l<=0,
                         (h<np.maximum(o,c))|(l>np.minimum(o,c)),h==l,v<0,v==0],
                        np.arange(1,9),default=0)
    return reasons, t!=before+1


class SRStream:
    """Pass consecutive closed feature rows, including invalid rows to mark resets."""
    def __init__(self, symbol, timeframe, config=None, *, market="spot", as_of_ms=None):
        if isinstance(config, dict):
            config = config.get(timeframe)
        self.config = config or SRConfig()
        self.symbol, self.timeframe, self.market = symbol, timeframe, market
        self.as_of_ms = as_of_ms
        self.zones = np.zeros((self.config.max_active_zones,19))
        self.state = np.zeros(5)
        self.last_open = self.last_timestamp = None
        self.config_hash = hashlib.sha256(json.dumps(asdict(self.config),sort_keys=True).encode()).hexdigest()

    def snapshot(self):
        return dict(symbol=self.symbol, timeframe=self.timeframe, market=self.market,
                    config_hash=self.config_hash, schema_version=VERSION,
                    last_open=self.last_open, last_timestamp=self.last_timestamp,
                    state=self.state.tolist(), zones=self.zones.tolist())

    def restore(self, data, *, expected_timestamp):
        identity = self.snapshot()
        for key in ("symbol","timeframe","market","config_hash","schema_version"):
            if data.get(key)!=identity[key]:
                raise ValueError("Stale checkpoint: "+key)
        if data["last_timestamp"] != expected_timestamp:
            raise ValueError("Stale timestamp")
        zones, state = np.asarray(data["zones"],float), np.asarray(data["state"],float)
        if (zones.shape!=self.zones.shape or state.shape!=self.state.shape or
                not np.isfinite(zones).all() or not np.isfinite(state).all()):
            raise ValueError("Invalid checkpoint")
        self.state, self.zones = state.copy(), zones.copy()
        self.last_open, self.last_timestamp = data["last_open"], data["last_timestamp"]
        return self

    def update(self, frame, *, events=False):
        cfg = self.config
        cutoff = self.as_of_ms if self.as_of_ms is not None else time.time_ns()//1000000
        n = len(frame)
        out = np.full((n,30),np.nan)
        logs = []
        self.breaks = 0
        self.reasons = np.zeros(n,dtype=int)
        if n:
            self.reasons, resets = quality(frame,self.timeframe,cutoff,self.last_open,self.last_timestamp)
            self.breaks = int(resets.sum())-int(self.last_timestamp is None)
            x = frame[["open_time","close_time","high","low","close","volume",
                       "last_swing_high","last_swing_low"]].to_numpy(dtype=float,na_value=np.nan,copy=True)
            x = np.ascontiguousarray(x)
            for j,side in enumerate(("high","low")):
                x[~frame["swing_"+side].eq(1).fillna(False).to_numpy(dtype=bool),6+j] = np.nan
            params = np.array([cfg.atr_period,cfg.zone_half_width_atr,cfg.merge_distance_atr,
                               cfg.breakout_buffer_atr,cfg.minimum_touches,cfg.touch_cooldown_bars,
                               cfg.retest_window,cfg.false_breakout_window,cfg.expire_bars,cfg.recency_bars],float)
            weights = np.array(cfg.weights,dtype=float)/sum(cfg.weights)
            # At most a touch and retest per zone plus two evictions and two creations.
            cap = 2*cfg.max_active_zones+4
            step = min(n,max(1,300000//cap)) if events else n
            buf = np.empty((step*cap if events else 0, len(LOG)))
            for i in range(0,n,step):
                sl = slice(i,i+step)
                length = _kernel(x[sl],self.reasons[sl]==0,resets[sl],self.zones,
                                 self.state,params,weights,out[sl],buf)
                if length:
                    logs.append(buf[:length].copy())
            self.last_open = int(x[-1,0]) if np.isfinite(x[-1,0]) else None
            self.last_timestamp = int(x[-1,1]) if np.isfinite(x[-1,1]) else None
        result = pd.DataFrame(out,index=frame.index,columns=COLUMNS).astype(DTYPES)
        if not events:
            return result
        log = pd.DataFrame(np.vstack(logs) if logs else np.empty((0,len(LOG))),columns=LOG)
        log["event"] = np.asarray(EVENTS,dtype=object)[log.event.to_numpy(dtype=int)]
        for key in ("open_time","close_time","zone_id","created_at","touches","role","break_time"):
            log[key] = log[key].astype("int64")
        return result, log


def support_resistance(frame, timeframe, config=None, *, symbol="", market="spot", as_of_ms=None):
    return SRStream(symbol,timeframe,config,market=market,as_of_ms=as_of_ms).update(frame)

