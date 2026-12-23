def pullback(f,d,k):
    wick = f.low if d==1 else f.high
    return ((f.ema_20-f.ema_50)*d>0)&((wick-f.ema_20)*d<=k*f.atr_14)&((f.close-f.ema_20)*d>0)
