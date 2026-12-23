"""Read-only v1 snapshots. No app startup hooks, no execution endpoints."""
import asyncio,sqlite3,time,json
from pathlib import Path
from .readiness import diagnose
from contextlib import closing
from datetime import datetime,timezone
from fastapi import APIRouter,WebSocket,WebSocketDisconnect,HTTPException
FILE=Path(__file__).resolve().parents[2]/'data/live/paper.sqlite'
router=APIRouter()
def performance(db,accounts):
    groups={}
    def bucket(a,name):
        return groups.setdefault((a,name),dict(account=a,period=name,exits=0,wins=0,profit=0.,loss=0.,net=0.,realized_r=0.,
            TP=0,SL=0,TIMEOUT=0,delay=0,cost=0,signals=0,rejections=0,drawdown=0))
    for kind,t,data in db.execute("SELECT kind,t,data FROM events WHERE kind IN ('trades','signals','rejections','equity') ORDER BY t"):
        v=json.loads(data);a=v.get('account',v.get('id'));d=datetime.fromtimestamp(t/1000,timezone.utc)
        for name in ['all',d.strftime('%Y-%m-%d'),d.strftime('%G-W%V'),d.strftime('%Y-%m')]+([v['symbol']] if 'symbol' in v else []):
            g=bucket(a,name)
            if kind=='signals':g['signals']+=v['decision']=='LONG'
            elif kind=='equity':g['drawdown']=max(g['drawdown'],v['drawdown'])
            elif kind=='rejections':g['rejections']+=1
            else:
                g['exits']+=1;g['wins']+=v['net']>0;g['net']+=v['net'];g['profit']+=max(0,v['net']);g['loss']-=min(0,v['net'])
                g['realized_r']+=v['realized_r'];g[v['reason']]+=1;g['delay']+=v['delay_ms']
                g['cost']+=v['fees']+(v['spread'] if v['mode']=='observed' else 0)
    for a in accounts:bucket(a['id'],'all')
    for g in groups.values():
        n=g['exits']
        g['profit_factor']=g['profit']/g['loss'] if g['loss'] else None
        for key,field in [('win_rate','wins'),('expectancy','net'),('delay_ms','delay'),('tp_rate','TP'),('sl_rate','SL'),('timeout_rate','TIMEOUT')]:
            g[key]=g[field]/n if n else None
    return dict(summary=list(groups.values()),incidents=db.execute("SELECT count(*) FROM events WHERE kind IN ('quality','missed')").fetchone()[0])
def read(name,arg=None):
    if not FILE.exists():raise HTTPException(503,'paper service not initialized')
    with closing(sqlite3.connect(FILE.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        def get(k,default=None):
            row=db.execute('SELECT v FROM kv WHERE k=?',(k,)).fetchone()
            return json.loads(row[0]) if row else default
        def tail(k,n=100):
            return [json.loads(r[0]) for r in db.execute('SELECT data FROM events WHERE kind=? ORDER BY t DESC LIMIT ?',(k,n))]
        ac=[get('account'+str(i)) for i in range(1,7)]
        st=get('status',{});ts=time.time_ns()//1000000
        if ts-st.get('heartbeat',0)>15000 and st.get('state')!='ERROR':st.update(state='DISCONNECTED',connected=False,fresh=False)
        st.update({k:get(k) for k in ['start','last_signal','last_inference','progress','thresholds','through']})
        pos=[p for a in ac for p in a['positions'].values()]
        rec=get('recommendations',[])
        for r in rec:
            r['active']=bool(r['decision']=='LONG' and st.get('connected') and st.get('fresh') and ts+st.get('offset_ms',0)<=r['entry_valid_until'])
        if name=='performance':data=performance(db,ac)
        elif name=='features':data=get('features:'+arg.upper())
        elif name=='accounts':data=ac if arg is None else next((a for a in ac if a['id']==arg),None)
        elif name=='recommendations':data=[r for r in rec if not arg or r['symbol']==arg.upper()]
        elif name=='snapshot':data=dict(health=st,markets=get('markets'),candles=get('candles'),predictions=tail('predictions',14),recommendations=rec,positions=pos,accounts=ac)
        elif name=='positions':data=pos
        elif name=='health':
            data=dict(st)
            try:data['readiness']=diagnose(db,ts,st,get('models',{}),ac)
            except (ValueError,KeyError,TypeError,IndexError,OSError,sqlite3.Error):
                data['readiness']={'status':'BLOCKED','reason':'Readiness evidence unavailable'}
        elif name=='status':data=st
        elif name in ('markets','models'):
            data=get(name,{})
            if name=='models':
                for j in data.values():j['age_days']=(ts-j['cutoff'])//86400000
        else:data=tail(name)
        if data is None:raise HTTPException(404,'not available')
        return dict(api_version=1,paper_only=True,as_of=ts,state=st.get('state','DISCONNECTED'),mode=get('mode'),data=data)
def endpoint(key):
    def fetch():return read(key)
    return fetch
for section,keys in [('live','status markets'),('ai','models predictions recommendations'),('paper','accounts positions trades equity performance rejections health missed')]:
    for key in keys.split():router.add_api_route('/api/'+section+'/'+key,endpoint(key),methods=['GET'],name=key)
@router.get('/api/live/features/{symbol}')
def features(symbol:str):return read('features',symbol)
@router.get('/api/ai/recommendations/{symbol}')
def recommendations(symbol:str):return read('recommendations',symbol)
@router.get('/api/paper/accounts/{account_id}')
def account(account_id:int):return read('accounts',account_id)
@router.websocket('/api/paper/ws')
async def updates(ws:WebSocket):
    await ws.accept()
    try:
        while True:
            await ws.send_json(await asyncio.to_thread(read,'snapshot'))
            await asyncio.sleep(1)
    except (WebSocketDisconnect,OSError):return
    except HTTPException:await ws.close(code=1013)

