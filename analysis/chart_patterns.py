"""Append-only chart geometry on confirmed StructureStream flags."""
from dataclasses import dataclass
from collections import deque
import hashlib
import math
import time

import numpy as np
import pandas as pd

from analysis.candlestick import INPUTS, STEPS
from analysis.market_structure import StructureConfig
from analysis.support_resistance import quality

PATTERNS = tuple("""double_top double_bottom triple_top triple_bottom head_and_shoulders
inverse_head_and_shoulders rounding_top rounding_bottom bull_flag bear_flag bull_pennant
bear_pennant cup_and_handle inverse_cup_and_handle ascending_triangle descending_triangle
symmetrical_triangle rising_wedge falling_wedge rectangle""".split())
SUMMARY = tuple("chart_"+s for s in """pattern_count bullish_count bearish_count pattern_quality
pattern_direction pattern_duration breakout_level pattern_height volume_confirmation
bars_since_confirmation""".split())
COLUMNS = PATTERNS+SUMMARY
FIELDS = list(INPUTS)+["swing_high","swing_low","last_swing_high","last_swing_low"]
RIGHT = StructureConfig().right_bars
FRAMES = ("15m","30m","1h","4h")


@dataclass(frozen=True)
class ChartConfig:
    min_pattern_bars: int = 10
    max_pattern_bars: int = 200
    pivot_tolerance_atr: float = .5
    breakout_buffer_atr: float = .15
    minimum_height_atr: float = 1.5
    minimum_pattern_quality: float = .6
    volume_confirmation_ratio: float = 1.2
    max_recent_pivots: int = 64
    weights: tuple = (.4,.2,.2,.1,.1)

    def __post_init__(self):
        if not (3 <= self.min_pattern_bars < self.max_pattern_bars and self.max_recent_pivots>=7
                and 0<=self.minimum_pattern_quality<=1 and len(self.weights)==5 and sum(self.weights)>0
                and all(math.isfinite(x) and x>=0 for x in (*self.weights,self.breakout_buffer_atr))
                and all(math.isfinite(x) and x>0 for x in (self.volume_confirmation_ratio,
                        self.pivot_tolerance_atr,self.minimum_height_atr))):
            raise ValueError("Invalid chart configuration")


def line(a,b):
    slope = (b[1]-a[1])/(b[0]-a[0])
    return slope,a[1]-slope*a[0]


def at(pair,x):
    return pair[0]*x+pair[1]


def geometry(points,atr,cfg):
    """Yield name, pivot suffix, direction, upper/lower lines, fit and height."""
    tol = atr*cfg.pivot_tolerance_atr
    minimum = cfg.minimum_height_atr*atr
    for n in (3,5,6,7):
        if len(points)<n:
            continue
        p = points[-n:]
        start,end = p[0][0],p[-1][0]
        span = end-start
        if not cfg.min_pattern_bars<=span<cfg.max_pattern_bars:
            continue
        s = p[0][2]
        y = [q[1]*s for q in p]
        if any((a-b)*(-1 if i%2 else 1)<=0 for i,(a,b) in enumerate(zip(y,y[1:]))):
            continue
        height = max(y)-min(y)
        if height<minimum:
            continue
        prior = y[0]-s*p[0][3]
        def shape(k,d,neck,error,h=height):
            cap = (0.,s*max(y))
            return (PATTERNS[k],p,d,*( (cap,neck) if s>0 else (neck,cap) ),
                    max(0.,1-.5*error/tol),h)
        if n in (3,5,7) and prior>=minimum:
            mirror = int(s<0)
            mid = (p[n//2][0]-start)/span
            if .25<=mid<=.75:
                if n==3 and abs(y[0]-y[2])<=tol and min(y[0],y[2])-y[1]>=minimum:
                    yield shape(mirror,-s,(0.,p[1][1]),abs(y[0]-y[2]))
                if n==5:
                    neck = line(p[1],p[3])
                    diff = abs(y[0]-y[4])
                    if abs(y[1]-y[3])<=2*tol and min(y[::2])-max(y[1::2])>=minimum:
                        spread = max(y[::2])-min(y[::2])
                        if spread<=tol:
                            yield shape(2+mirror,-s,neck,spread)
                        if diff<=tol and y[2]-max(y[0],y[4])>tol:
                            yield shape(4+mirror,-s,neck,diff)
                if n==7:
                    # Concave quadratic through equalized rims with a central crest.
                    edge = (y[0]+y[6])/2
                    peak = min(y[2],y[4])-edge
                    error = max(abs(y[i]-edge-4*peak*x*(1-x))
                                for i in (0,2,4,6) for x in [(p[i][0]-start)/span])
                    if peak>=minimum and error<=tol and y[3]>max(y[1],y[5]) and abs(y[1]-y[5])<=tol:
                        yield shape(6+mirror,-s,line(p[1],p[5]),error)
        if n==6 and prior>=minimum:
            depth = min(y[0],y[4])-min(y[1],y[3])
            handle = y[4]-y[5]
            error = max(abs(y[0]-y[4]),abs(y[1]-y[3]))
            if (depth>=minimum and error<=tol and .1*depth<=handle<=.5*depth
                    and y[2]<min(y[0],y[4])-.35*depth and
                    p[5][0]-p[4][0] <= (p[4][0]-start)*.5):
                yield shape(12+int(s<0),s,(0.,s*min(y)),error)
        if n<6:
            continue
        channel = p[-6:]
        high,low = (channel[::2],channel[1::2]) if channel[0][2]>0 else (channel[1::2],channel[::2])
        u,l = line(high[0],high[2]),line(low[0],low[2])
        err = max(abs(at(a,b[1][0])-b[1][1]) for a,b in ((u,high),(l,low)))
        x = channel[0][0]
        w = at(u,x)-at(l,x)
        last = at(u,end)-at(l,end)
        if err>tol or w<minimum or last<=0:
            continue
        a,b = u[0]*(end-x),l[0]*(end-x)
        converge = last<=.8*w
        parallel = abs(a-b)<=tol
        fit = 1-.5*err/tol
        if n==6:
            k = None
            if abs(a)<=tol and abs(b)<=tol and parallel:
                k = 19
            elif converge:
                if abs(a)<=tol and b>tol:
                    k = 14
                elif abs(b)<=tol and a<-tol:
                    k = 15
                elif a<-tol and b>tol:
                    k = 16
                elif a>tol and b>a:
                    k = 17
                elif b<-tol and a<b:
                    k = 18
            if k is not None:
                yield PATTERNS[k],p,{14:1,15:-1,17:-1,18:1}.get(k,0),u,l,fit,w
        else:
            pole = y[0]-y[1]
            if pole>=max(3*atr,2*w) and x-start<=end-x and min(y[1:])>=y[1] and max(y[1:])-y[1]<=.6*pole:
                if parallel and a*s>tol and b*s>tol:
                    yield PATTERNS[8+int(s>0)],p,-s,u,l,fit,pole
                if converge and a<-tol and b>tol:
                    yield PATTERNS[10+int(s>0)],p,-s,u,l,fit,pole


class ChartStream:
    def __init__(self,symbol,tf,config=ChartConfig(),*,market="spot",as_of_ms=None):
        if tf not in FRAMES or market not in ("spot","usdm"):
            raise ValueError("Unsupported chart feed")
        self.symbol,self.tf,self.cfg,self.market = symbol,tf,config,market
        self.step,self.cutoff = STEPS[tf],as_of_ms
        self.previous = self.end = None
        self.reset()

    def reset(self):
        self.active = {}
        self.points = []
        self.bars = deque(maxlen=24)
        self.atr = self.run = 0
        self.age = None

    def form(self,x,stamp):
        for name,p,d,u,l,fit,height in geometry(self.points,self.atr,self.cfg):
            times = [q[0]*self.step for q in p]
            key = f"binance/{self.market}/{self.symbol}/{self.tf}/{name}/{times}"
            pid = hashlib.sha256(key.encode()).hexdigest()[:32]
            if pid in self.active:
                continue
            if not at(l,x)<=self.bars[-1][0]<=at(u,x):
                continue
            gaps = [b[0]-a[0] for a,b in zip(p,p[1:])]
            consistency = min(gaps)/max(gaps)
            contraction = float(p[-1][4]<p[0][4])
            self.active[pid] = dict(symbol=self.symbol,market=self.market,timeframe=self.tf,
                pattern_id=pid,pattern_name=name,direction=d,start_time=times[0],end_time=times[-1],
                formation_time=stamp,pivot_times=times,pivot_prices=[q[1] for q in p],
                pivot_confirmations=[t+(RIGHT+1)*self.step-1 for t in times],
                upper=list(u),lower=list(l),pattern_height=height,atr=self.atr,
                fit=fit,consistency=consistency,contraction=contraction,duplicates=0)
            self.log(self.active[pid],"forming",stamp,x,d)

    def log(self,c,status,stamp,x,d,score=None,vol=None):
        level = at(c["upper" if d>=0 else "lower"],x)
        self.events.append(dict(c,status=status,event_time=stamp,direction=d,
            confirmation_time=stamp if status=="confirmed" else None,
            invalidation_time=stamp if status=="invalidated" else None,
            neckline=level,breakout_level=level+d*self.cfg.breakout_buffer_atr*c["atr"],
            quality=score,volume_confirmation=vol,duration=x-c["start_time"]//self.step+1))

    def evaluate(self,x,stamp,price,volume):
        hits = {}
        for key,c in list(self.active.items()):
            u,l = at(c["upper"],x),at(c["lower"],x)
            buf = self.cfg.breakout_buffer_atr*c["atr"]
            d = 1 if price>u+buf else -1 if price<l-buf else 0
            status = None
            if x-c["start_time"]//self.step>=self.cfg.max_pattern_bars or u<=l:
                status = "expired"
            elif d and c["direction"] not in (0,d):
                status = "invalidated"
            elif d:
                vol = int(volume>=self.cfg.volume_confirmation_ratio*sum(q[1] for q in list(self.bars)[-20:])/20)
                excess = (price-u if d>0 else l-price)/c["atr"]
                factors = (c["fit"],c["consistency"],min(1.,excess),c["contraction"],vol)
                score = sum(a*b for a,b in zip(self.cfg.weights,factors))/sum(self.cfg.weights)
                if score>=self.cfg.minimum_pattern_quality:
                    self.log(c,"confirmed",stamp,x,d,score,vol)
                    hits.setdefault(c["pattern_name"],[]).append(self.events[-1])
                else:
                    status = "invalidated"
            else:
                continue
            if status:
                self.log(c,status,stamp,x,c["direction"])
            del self.active[key]
        winners = []
        for group in hits.values():
            group.sort(key=lambda e:(-e["quality"],e["pattern_id"]))
            group[0]["duplicates"] = len(group)-1
            for other in group[1:]:
                other["status"] = "suppressed"
                other["confirmation_time"] = None
            winners.append(group[0])
        return sorted(winners,key=lambda e:(-e["quality"],PATTERNS.index(e["pattern_name"])))

    def update(self,f):
        for k,v in (("market",self.market),("symbol",self.symbol),("timeframe",self.tf),("venue","binance")):
            if k in f and not f[k].eq(v).fillna(False).all():
                raise ValueError("Mixed identity")
        cfg = self.cfg
        reason,gaps = quality(f,self.tf,self.cutoff or time.time_ns()//1000000,self.previous,self.end)
        self.events = []
        out = np.full((len(f),30),np.nan)
        arrays = [f[k].to_numpy(dtype=float,na_value=np.nan) for k in FIELDS]
        for i,(t,end,o,h,l,close,v,sh,sl,ph,pl) in enumerate(zip(*arrays)):
            t,end = int(t),int(end)
            x = t//self.step
            if reason[i] or gaps[i]:
                for c in self.active.values():
                    self.log(c,"invalidated",end,x,c["direction"])
                self.reset()
            self.previous,self.end = t,end
            if reason[i]:
                continue
            self.run += 1
            if self.run>=max(21,cfg.min_pattern_bars+RIGHT+1):
                hits = self.evaluate(x,end,close,v)
                out[i,:23] = 0
                for e in hits:
                    out[i,PATTERNS.index(e["pattern_name"])] = 1
                    out[i,20] += 1
                    out[i,21 if e["direction"]==1 else 22] += 1
                if hits:
                    top = hits[0]
                    out[i,23:29] = [top[k] for k in ("quality","direction","duration","breakout_level",
                                                       "pattern_height","volume_confirmation")]
                    self.age = 0
                elif self.age is not None:
                    self.age += 1
                if self.age is not None:
                    out[i,29] = self.age
            prev = self.bars[-1][0] if self.bars else close
            tr = max(h-l,abs(h-prev),abs(l-prev))
            self.atr += (tr-self.atr)/min(14,self.run)
            self.bars.append((close,v,h,l))
            if self.run<7 or (sh==1)==(sl==1):
                continue
            side,price = (1,ph) if sh==1 else (-1,pl)
            if price!=self.bars[-1-RIGHT][2 if side==1 else 3]:
                raise ValueError("Structure pivot origin mismatch")
            point = (x-RIGHT,price,side,self.bars[max(0,len(self.bars)-RIGHT-11)][0],
                     self.bars[-1-RIGHT][1])
            if self.points and self.points[-1][2]==side:
                if side*(price-self.points[-1][1])<=0:
                    continue
                self.points.pop()
            self.points.append(point)
            self.points = self.points[-cfg.max_recent_pivots:]
            if self.run>=max(20,cfg.min_pattern_bars+RIGHT):
                self.form(x,end)
        return pd.DataFrame({k:pd.array(out[:,j],dtype="Int32" if j in (25,29) else "Int8")
                             if j not in (23,26,27) else out[:,j] for j,k in enumerate(COLUMNS)},
                             index=f.index),self.events

