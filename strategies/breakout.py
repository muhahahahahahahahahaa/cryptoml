def breakout(f,d,k):
    return (f.resistance_breakout if d==1 else f.support_breakdown)>=k
