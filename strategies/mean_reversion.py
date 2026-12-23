def mean(f,d,k):
    if d==1:
        return (f.close<f.bb_lower)&(f.rsi_14<=k)
    return (f.close>f.bb_upper)&(f.rsi_14>=100-k)
