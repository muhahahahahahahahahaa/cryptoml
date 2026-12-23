from numba import njit

@njit(cache=True)
def update(best,worst,entry,d,high,low):
    a,b = d*(high-entry),d*(low-entry)
    return max(best,a,b),min(worst,a,b)
