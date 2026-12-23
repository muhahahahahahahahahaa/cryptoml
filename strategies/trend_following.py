def trend(f,d,k):
    return ((f.ema_20-f.ema_50)*d>0)&(f.tf1h_market_trend==d)&(f.adx_14>=k)
