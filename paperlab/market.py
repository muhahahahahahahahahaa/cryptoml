"""Public Spot data only. No account, key, signature or order methods."""
import asyncio,random,httpx
from websockets.asyncio.client import connect as wsconnect
from .state import *
URL='wss://stream.binance.com:443/stream?streams='+'/'.join(s.lower()+'@'+ch for s in SYMS for ch in ('kline_1m','bookTicker'))
def backoff(n):return min(90,2**min(7,n))+random.random()
def candle(a,t,src,exchange=None):
    names='open_time open high low close volume close_time quote_asset_volume number_of_trades taker_buy_volume'.split()
    d={k:(int(v) if i in [0,6,8] else float(v)) for i,(k,v) in enumerate(zip(names,a))}
    return dict(**d,received=t,source=src,event_time=exchange,quality='closed')
def parse(msg,t):
    a=msg['data'];s=a['s']
    if s not in SYMS:raise ValueError('scope')
    if 'k' in a:
        k=a['k']
        if k['i']!='1m' or int(k['t'])<START:return s,None,None
        row=candle([k[x] for x in 't o h l c v T q n V'.split()],t,'ws',a['E']) if k['x'] else None
        return s,dict(last=float(k['c']),event_time=int(a['E']),last_received=t),row
    b,B,p,P=map(float,[a['b'],a['B'],a['a'],a['A']])
    if not (0<b<=p and min(B,P)>0 and math.isfinite(b+B+p+P)):raise ValueError('quote')
    return s,dict(bid=b,ask=p,bid_qty=B,ask_qty=P,spread=p-b,update=int(a['u']),received=t,book_event_time=a.get('E')),None
def merge(old,item):
    if not item:return old
    if 'update' in item and item['update']<=old.get('update',-1):return old
    if 'last' in item and item['event_time']<=old.get('event_time',-1):return old
    return dict(old,**item)
def rules(meta):
    out={}
    for s in meta['symbols']:
        if s['symbol'] not in SYMS or s['status']!='TRADING' or not s['isSpotTradingAllowed']:continue
        f={x['filterType']:x for x in s['filters']}
        lot=f['LOT_SIZE'];price=f['PRICE_FILTER'];no=f.get('NOTIONAL',f.get('MIN_NOTIONAL'))
        market=f.get('MARKET_LOT_SIZE',lot)
        qmax=[float(x['maxQty']) for x in [lot,market] if float(x['maxQty'])>0]
        out[s['symbol']]=dict(tick=float(price['tickSize']),step=max(float(lot['stepSize']),float(market['stepSize'])),
            min_qty=max(float(lot['minQty']),float(market['minQty'])),max_qty=min(qmax),
            min_value=float(no['minNotional']),max_value=float(no.get('maxNotional',1e30)) or 1e30,
            min_price=float(price['minPrice']),max_price=float(price['maxPrice']) or 1e30)
    if set(out)!=set(SYMS):raise ValueError('missing symbol filters')
    return out
class Public:
    def __init__(self,client):
        self.client=client;self.offset=0;self.retry=0
    async def request(self,path,**params):
        if path not in ['time','exchangeInfo','klines']:raise ValueError('public data only')
        if path=='klines' and not (params['symbol'] in SYMS and START<=params['startTime']<=params['endTime']<now()+self.offset):raise ValueError('locked request')
        if time.monotonic()<self.retry:raise ConnectionError('rate backoff')
        errors=[]
        for host in ['data-api.binance.vision','api.binance.com']:
            try:
                r=await self.client.get('https://'+host+'/api/v3/'+path,params=params)
                if r.status_code in (418,429):
                    self.retry=time.monotonic()+max(60,int(r.headers.get('Retry-After',120)))
                    raise ConnectionError('rate limited')
                r.raise_for_status()
                return r.json()
            except (httpx.HTTPError,ValueError) as exc:errors.append(str(exc)[:200])
        raise ConnectionError(' | '.join(errors))
    async def sync(self):
        a=now();t=(await self.request('time'))['serverTime'];b=now()
        self.offset=t-(a+b)//2
        if t<START or abs(self.offset)>120000 or b-a>8000:raise ValueError('unsafe clock offset '+str(self.offset))
        if abs(self.offset)>5000:
            a=now();u=(await self.request('time'))['serverTime'];b=now()
            delta=u-(a+b)//2
            if u<=t or abs(delta-self.offset)>1500 or b-a>3000:raise ValueError('unstable exchange clock')
            self.offset=delta
    async def recover(self,db,s,start,end):
        if start<START or start%MIN or end%MIN:raise ValueError('invalid bounds')
        n=0
        while start<end:
            stop=min(end,start+1000*MIN)
            arr=await self.request('klines',symbol=s,interval='1m',startTime=start,endTime=stop-1,limit=1000)
            with db:
                for a in arr:
                    if not start<=int(a[0])<stop:raise ValueError('range mismatch')
                    n+=accept(db,s,candle(a,now(),'rest'),now()+self.offset)
            start=stop
            await asyncio.sleep(.12)
        return n
async def smoke(seconds=18):
    with writer():
        db=connect()
        async with httpx.AsyncClient(timeout=7) as client:
            p=Public(client)
            await p.sync()
            sets=rules(await p.request('exchangeInfo',symbols=dumps(SYMS)))
            end=(now()+p.offset)//MIN*MIN
            for s in SYMS:
                await p.recover(db,s,end-3*MIN,end)
                print(s,len(bars(db,s,end-3*MIN,end)),sets[s],flush=True)
            quotes={}
            async with wsconnect(URL,open_timeout=10,close_timeout=2,max_queue=128) as ws:
                until=time.monotonic()+seconds
                while time.monotonic()<until:
                    s,item,row=parse(json.loads(await asyncio.wait_for(ws.recv(),8)),now())
                    quotes[s]=merge(quotes.get(s,{}),item)
                    if row:
                        with db:accept(db,s,row,now()+p.offset)
                    if all('received' in quotes.get(a,{}) and 'last' in quotes[a] for a in SYMS):break
            print('WebSocket coverage',sorted(quotes),flush=True)
            if not all('received' in quotes.get(a,{}) and 'last' in quotes[a] for a in SYMS):raise ConnectionError('incomplete stream')
            with db:
                for s,q in quotes.items():event(db,'quotes',s,q['received'],dict(symbol=s,**q))
                put(db,'smoke',dict(symbols=SYMS,offset=p.offset,time=now()))
        db.close()
if __name__=='__main__':asyncio.run(smoke())

