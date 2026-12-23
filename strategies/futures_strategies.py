def oi(f,d,k):
    return (f.oi_change_4>=k)&(f.return_1*d>0)

def funding(f,d,k):
    return f.funding_zscore*d<=-k
