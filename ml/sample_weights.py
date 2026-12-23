import numpy as np

def uniqueness(start,end):
    """Time integral of inverse concurrency on inclusive ms intervals."""
    if np.any(end<start):
        raise ValueError("Negative duration")
    keys,idx = np.unique(np.r_[start,end+1],return_inverse=True)
    i,j = np.split(idx,2)
    n = np.cumsum(np.bincount(i,minlength=len(keys))-np.bincount(j,minlength=len(keys)))
    area = np.r_[0.,np.cumsum(np.diff(keys)/np.maximum(n[:-1],1))]
    return n[i],(area[j]-area[i])/(end+1-start)

def weights(method,start,end,labels,half_life_days=180):
    if method=="uniqueness":
        return uniqueness(start,end)[1]
    if method=="decay":
        if half_life_days<=0:
            raise ValueError("Half-life")
        return 2.**((start-start.max())/(half_life_days*86400000))
    if method=="class":
        _,i,n = np.unique(labels,return_inverse=True,return_counts=True)
        return len(labels)/(len(n)*n[i])
    raise ValueError("Choose one weighting method")
