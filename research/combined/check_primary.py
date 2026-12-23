from research.combined.metrics import *
for e in ENTRIES:
 for p in ['P00','P15']:
    l,b,z=read(path('full',e,p))
    l=regimes(enrich(l))
    a,_=summary(dict(entry=e,policy=p),l,b,z)
    print(e,p,a['total'],len(l),a['timeout'],a['minute_dd'],a['risk_minutes'],list(recent({},returns(b),l))[-1],flush=True)
    list(rec(e,p,z,l))
