def bounce(f,d,k):
    return (d==1)&(f.near_support>=k)&(f.close>f.open)

def rejection(f,d,k):
    return (d==-1)&(f.near_resistance>=k)&(f.close<f.open)

def reversal(f,d,k):
    return (f.bullish_choch if d==1 else f.bearish_choch)>=k
