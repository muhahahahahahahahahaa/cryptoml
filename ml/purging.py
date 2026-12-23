import numpy as np

def purged(decision,end,left,right,gap=0):
    if gap<0 or right<=left:
        raise ValueError("Invalid split")
    eligible = (decision>=left)&(decision<right)&np.isfinite(end)
    overlap = eligible&(end>=right-gap)
    return eligible&~overlap,overlap
