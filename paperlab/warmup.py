"""Permitted post-holdout candle recovery only. No historical entries."""
from .market import *
def gaps(db,s,start,end):
    if start<START:raise ValueError('locked')
    left=start
    for t, in db.execute('SELECT t FROM bars WHERE s=? AND t>=? AND t<? ORDER BY t',(s,start,end)):
        if t>left:yield left,t
        left=t+MIN
    if left<end:yield left,end
async def repair(p,db,days=120):
    end=(now()+p.offset)//MIN*MIN
    start=max(START,end-days*DAY)
    stats={}
    for s in SYMS:
        for a,b in list(gaps(db,s,start,end)):
            await p.recover(db,s,a,b)
        missing=sum((b-a)//MIN for a,b in gaps(db,s,start,end))
        stats[s]=dict(from_ms=start,until_ms=end,missing=missing,available=(end-start)//MIN-missing)
        print(s,stats[s],flush=True)
    with db:put(db,'coverage',stats)
    return stats
async def run():
    with writer():
        db=connect()
        async with httpx.AsyncClient(timeout=10) as client:
            p=Public(client);await p.sync()
            print('offset',p.offset,flush=True)
            await repair(p,db)
            export(db)
        db.close()
if __name__=='__main__':asyncio.run(run())

