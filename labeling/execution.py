import numpy as np
M = 60000

def entries(decision,minutes,latency):
    at = ((decision+latency+M-1)//M)*M
    idx = np.searchsorted(minutes,at)
    idx = np.minimum(idx,len(minutes)-1)
    return at,idx,minutes[idx]==at
