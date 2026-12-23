def retest(f,d,k):
    return (f.support_retest if d==1 else f.resistance_retest)>=k
