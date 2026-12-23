import numpy as np
from numba import njit
from .execution import M
from .excursions import update

REASONS = np.array(["incomplete","invalid","tp","sl","timeout","ambiguous","gap_tp","gap_sl"])

@njit(cache=True)
def scan(times,ohlc,segment,starts,present,ok,sl,tp,d,length):
    # Lower bounds on excursions. Ignore unknown ordering of extremes on a touch bar.
    out = np.full((len(starts),10),np.nan)
    for i in range(len(starts)):
        j = starts[i]
        out[i,0] = 0
        if not present[i]:
            continue
        if not ok[i]:
            out[i,0] = 1
            continue
        e = ohlc[j,0]
        best = worst = 0.
        for n in range(length):
            k = j+n
            if k>=len(times) or times[k]!=times[j]+M*n or segment[k]!=segment[j]:
                break
            o,h,l,c = ohlc[k]
            best,worst = update(best,worst,e,d,o,o)
            good,bad = (h,l) if d==1 else (l,h)
            win,lose = d*(good-tp[i,0])>=0,d*(bad-sl[i])<=0
            price = np.nan
            t = times[k]
            if d*(o-tp[i,0])>=0:
                reason,price = 6,o
                for m in range(3):
                    if d*(o-tp[i,m])>=0:
                        out[i,6+m] = n
            elif d*(o-sl[i])<=0:
                reason,price = 7,o
                out[i,9] = n
            elif win and lose:
                reason = 5
                t += M-1
            elif win:
                reason,price = 2,tp[i,0]
                out[i,6] = n+1
                t += M-1
            elif lose:
                reason,price = 3,sl[i]
                out[i,9] = n+1
                t += M-1
            else:
                best,worst = update(best,worst,e,d,h,l)
                if n+1<length:
                    continue
                reason,price = 4,c
                t += M-1
            out[i,0],out[i,1],out[i,2] = reason,t,price
            out[i,5] = n+1 if t!=times[k] else n
            if reason!=5:
                best,worst = update(best,worst,e,d,price,price)
                out[i,3],out[i,4] = best,worst
            break
    return out
