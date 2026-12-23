import numpy as np

def settlements(start,end,events,d,entry,intrabar):
    if events is None:
        return np.zeros(len(start))
    t,amount,breaks = events
    if not len(t):
        return np.full(len(start),np.nan)
    a,b = np.searchsorted(t,start,"right"),np.searchsorted(t,end,"right")
    sums = np.r_[0.,np.nancumsum(amount)]
    bad = np.r_[0,np.cumsum(~np.isfinite(amount))]
    gaps = np.r_[0,np.cumsum(breaks)]
    # An unknown interval can also overlap trades ending before the next event.
    right = np.minimum(len(t),np.searchsorted(t,end,"left")+1)
    stale = (start<t[0])|(end>t[-1]+12*3600000)|(gaps[right]!=gaps[a])
    uncertain = intrabar&(np.searchsorted(t,end-59999,"right")!=b)
    return np.where(stale|uncertain|(bad[b]!=bad[a])|~np.isfinite(end),np.nan,d*(sums[b]-sums[a])/entry)

def costs(e,x,d,sl,funding,c):
    ratio = x/e
    gross = d*(x-e)/e
    commission = c.entry_fee+c.exit_fee*ratio
    spread = (1+ratio)*c.spread/2
    slip = (1+ratio)*c.slippage
    risk = abs(e-sl)/e
    net = gross-commission-spread-slip-funding
    with np.errstate(divide="ignore",invalid="ignore"):
        return dict(gross_return=gross,net_return=net,commission_cost=commission,
                    spread_cost=spread,slippage_cost=slip,funding_cost=np.where(np.isfinite(x),funding,np.nan),
                    gross_r_multiple=gross/risk,net_r_multiple=net/risk)

