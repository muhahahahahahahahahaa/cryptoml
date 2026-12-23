from .breakout import breakout

def volume_breakout(f,d,k):
    return breakout(f,d,1)&(f.volume_ratio>=k)

def cvd(f,d,k):
    return (f.bullish_cvd_divergence if d==1 else f.bearish_cvd_divergence)>=k
