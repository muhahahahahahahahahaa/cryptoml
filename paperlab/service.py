"""Single writer. The optional ASGI application has read-only access."""
import argparse,sys,psutil
from .market import *
from websockets.exceptions import WebSocketException
from .warmup import repair
from .engine import Live,STEP,missed,execute,recover_positions,mark
from .models import registry,sha
def validated():
    for name,digest in [('models','e936f63af9beb4df2e2e7bcfbf8acb85493e023c18b622e9d1829d64428f54ba'),('parity','8bd0e51196932041f44b6b6e9293f254c222ac51d57bf1ce4152c0c16cbc47ed')]:
        if sha(HOME/'checkpoints'/(name+'.json'))!=digest:raise ValueError('unverified checkpoint '+name)
    return registry()

async def stream(p,db,live,home,args,halt):
    ac=accounts(db);log=logger(home);proc=psutil.Process()
    status=get(db,'status',{})
    def report(state,**kw):
        status.update(kw,state=state,heartbeat=now(),offset_ms=p.offset,mode=args.mode,stage=args.stage,
            ram_mb=round(proc.memory_info().rss/2**20,1),cpu_percent=proc.cpu_percent()/psutil.cpu_count(),
            disk_free_gb=round(shutil.disk_usage(home).free/2**30,2))
        put(db,'status',status)
    def stopped():return halt.is_set() or (home/'STOP').exists()
    failures=0;until=None
    while not stopped():
        try:
            if until and time.monotonic()>=until:return
            with db:report('DISCONNECTED',connected=False)
            await p.sync()
            filters=rules(await p.request('exchangeInfo',symbols=dumps(SYMS)))
            cover=await repair(p,db,args.retention)
            missing=sum(x['missing'] for x in cover.values())
            end=cover[SYMS[0]]['until_ms']
            latest={s:bars(db,s,end-MIN,end)[0] for s in SYMS}
            with db:
                for a in ac:
                    if args.stage=='paper':recover_positions(db,a,end,filters)
                missed(db,now()+p.offset)
                live.update(db,end)
                if live.models and not get(db,'recommendations'):
                    live.decide(db,ac,now()+p.offset,{},filters,latest,p.offset,True)
                put(db,'filters',filters)
                report('DEGRADED',missing=missing)
            export(db,home,args.retention)
            if now()+p.offset>=end+MIN:
                new_end=(now()+p.offset)//MIN*MIN
                for sym in SYMS:
                    await p.recover(db,sym,end,new_end)
                    latest[sym]=bars(db,sym,new_end-MIN,new_end)[0]
                with db:
                    if args.stage=='paper':
                        for a in ac:recover_positions(db,a,new_end,filters)
                    live.update(db,new_end)
                    missed(db,now()+p.offset)
            print('starting WS',live.progress,flush=True)
            quotes={};stamp=0;sample=0;last=now();sync=last;archive=last//3600000
            async with wsconnect(URL,open_timeout=10,close_timeout=2,max_queue=128,ping_interval=20,ping_timeout=10) as ws:
                if until is None and args.seconds:until=time.monotonic()+args.seconds
                while not stopped():
                    if until and time.monotonic()>=until:return
                    msg=json.loads(await asyncio.wait_for(ws.recv(),10))
                    local=now();t=local+p.offset
                    if local-last>10000 or local<last-1000:raise ConnectionError('wake or clock jump')
                    last=local
                    s,item,row=parse(msg,local)
                    old=quotes.get(s,{})
                    if item and 'last' in item:
                        k=msg['data']['k'];item.update(minute=k['t'],open=float(k['o']))
                    if item:item['time']=t
                    if item and 'last' in item:item.pop('time')
                    q=merge(old,item)
                    quotes[s]=q
                    if row and row['close_time']>=t:
                        if row['close_time']-t>1000:raise ConnectionError('early candle')
                        await asyncio.sleep((row['close_time']+1-t)/1000)
                        t=now()+p.offset
                    if row:
                        with db:
                            if not accept(db,s,row,t):row=None
                            elif row['open_time']>latest[s]['open_time']:
                                if row['open_time']!=latest[s]['open_time']+MIN:raise ConnectionError('gap')
                                latest[s]=row
                            else:row=None
                    if args.stage=='paper' and (q is not old or row) and any(s in a['pending'] or s in a['positions'] for a in ac):
                        with db:
                            data=dict(item or {},time=t)
                            if latest[s]['close_time']+1<t//MIN*MIN:
                                # An observed exit can still use the bid. Do not size against stale liquidity.
                                data['allow_entry']=False
                            execute(db,ac,s,data,row,filters[s],t,latest[s]['quote_asset_volume'])
                    if local-stamp<1000:continue
                    stamp=local
                    if local-sync>300000:
                        await p.sync();sync=local
                        if abs(p.offset+local-t)>1500:raise ConnectionError('clock change')
                    if local//3600000!=archive:
                        export(db,home,args.retention);archive=local//3600000
                        filters=rules(await p.request('exchangeInfo',symbols=dumps(SYMS)))
                    d=t//STEP*STEP
                    closed=min(r['close_time']+1 for r in latest.values())
                    if t-closed>75000:raise ConnectionError('missing candle')
                    fresh=all(local-quotes.get(k,{}).get('received',0)<=10000 and 0<=t-quotes.get(k,{}).get('event_time',0)<=15000 for k in SYMS)
                    with db:
                        for a in ac:
                            if args.stage=='paper':
                                for key,r in list(a['pending'].items()):
                                    if t>r['entry_valid_until']:
                                        from .paper import reject
                                        reject(db,a,key,t,'expired');del a['pending'][key]
                                        put(db,'account'+str(a['id']),a)
                        missed(db,t)
                        if d>get(db,'through') and closed>=d and not missing and (fresh or t-d>=10000):
                            live.update(db,d)
                            if live.models:live.decide(db,ac,d,quotes,filters,latest,p.offset)
                            else:put(db,'through',d)
                        state='DEGRADED' if missing else 'STALE' if not fresh else 'READY' if live.progress and all(v['ready'] for v in live.progress.values()) else 'WARMING_UP'
                        if local-sample>=args.sample*1000:
                            sample=local
                            for sym,v in quotes.items():event(db,'quotes',sym,t,dict(symbol=sym,**v))
                            if args.stage=='paper':
                                for a in ac:
                                    mark(a,t);put(db,'account'+str(a['id']),a)
                                    event(db,'equity',str(a['id']),t//MIN*MIN,{k:a[k] for k in ['id','cash','equity','drawdown','daily_pnl']}|dict(time=t))
                            log.info(dumps(dict(time=t,state=state,closed=closed)))
                        put(db,'markets',quotes);put(db,'candles',latest)
                        report(state,connected=True,last_event=t,closed=closed,next_inference=d+STEP,fresh=fresh)
                    if fresh:failures=0
                    if missing:raise ConnectionError('incomplete recovery')
                    if status['disk_free_gb']<1:raise ValueError('data or storage guard')
        except (ConnectionError,TimeoutError,OSError,WebSocketException,IndexError) as exc:
            failures+=1
            with db:
                report('DISCONNECTED',connected=False,error=repr(exc),reconnects=status.get('reconnects',0)+1)
                event(db,'quality','disconnect',now(),status)
            log.warning(dumps(status));print(repr(exc),flush=True)
            delay=backoff(failures)
            for _ in range(int(delay*4)+1):
                if stopped() or until and time.monotonic()>=until:return
                await asyncio.sleep(.25)

async def run(args):
    home=HOME if args.mode=='observed' else HOME/'baseline'
    with writer(home):
        (home/'STOP').unlink(missing_ok=True)
        db=connect(home,args.mode);server=task=None;halt=asyncio.Event()
        try:
            if args.stage!='paper' and any(a['positions'] or a['pending'] for a in accounts(db)):
                raise ValueError('resume paper stage to manage existing exposure')
            if args.api:
                import uvicorn
                sys.path.insert(0,str(BASE/'backend'))
                from main import app
                from routes import paper_v1
                paper_v1.FILE=home/'paper.sqlite'
                server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=args.port))
                task=asyncio.create_task(server.serve())
                task.add_done_callback(lambda _:halt.set())
            models=validated() if args.stage in ('infer','paper') else {}
            with db:put(db,'models',{k:{a:b for a,b in j.items() if a not in ('coef','intercept','threshold')}|dict(age_days=(now()-j['cutoff'])//DAY) for k,(_,j) in models.items()})
            async with httpx.AsyncClient(timeout=10) as client:
                await stream(Public(client),db,Live(models,args.stage),home,args,halt)
        except Exception as exc:
            with db:put(db,'status',dict(state='ERROR',error=repr(exc),connected=False,heartbeat=now()))
            logger(home).exception(dumps(dict(error=repr(exc))))
            raise
        finally:
            st=get(db,'status',{})
            if st.get('state')!='ERROR':
                with db:put(db,'status',dict(st,state='DISCONNECTED',connected=False,heartbeat=now(),fresh=False))
            db.close()
            if server:
                server.should_exit=True
                await task
if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--stage',choices=['collect','features','infer','paper'],default='paper')
    cli.add_argument('--mode',choices=['baseline','observed'],default='observed')
    cli.add_argument('--seconds',type=int,default=0)
    cli.add_argument('--sample',type=int,default=5)
    cli.add_argument('--api',action='store_true')
    cli.add_argument('--port',type=int,default=8000)
    cli.add_argument('--retention',type=int,default=120)
    args=cli.parse_args()
    if args.sample<1 or args.retention<120:cli.error('sample >=1 and retention >=120 required')
    asyncio.run(run(args))

