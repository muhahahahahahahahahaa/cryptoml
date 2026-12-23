"""Durable paper-only state. No write access is needed by the API."""
import os,time,sqlite3,json,shutil,logging,math
from pathlib import Path
from contextlib import contextmanager
from logging.handlers import RotatingFileHandler

BASE=Path(__file__).resolve().parents[1]
HOME=BASE/'data/live'
MIN=60000
DAY=86400000
START=1796083200000
SYMS='BTCUSDT ETHUSDT DOGEUSDT SHIBUSDT BNBUSDT XRPUSDT SOLUSDT'.split()
PAIRS=[('E1','P15'),('E3','P10'),('E3','P15'),('E3','P06'),('E1','P00'),('E3','P00')]
def now():return time.time_ns()//1000000
def dumps(x):return json.dumps(x,allow_nan=False,separators=(',',':'),default=lambda a:a.item())
def config():
    j=json.loads((BASE/'data/ml/experiments/exit_research_v2/experiment_manifest.json').read_text(encoding='utf-8-sig'))
    if j['entries']['E1']!=['M0','A'] or j['entries']['E3']!=['M3','top05']:raise ValueError('entry identity')
    for p,a in {'P00':(1.5,2,240,0),'P06':(1.5,3,360,0),'P10':(2,2,360,0),'P15':(2,3,360,.15)}.items():
        if tuple(j['policies'][p][k] for k in ['sl','tp','hold','cap'])!=a:raise ValueError('policy identity')
    return j
@contextmanager
def writer(home=HOME):
    home.mkdir(parents=True,exist_ok=True)
    with (home/'writer.lock').open('a+b') as f:
        f.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
def connect(home=HOME,mode='observed'):
    for name in 'spot candles quotes features predictions signals checkpoints quality'.split():(home/name).mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(home/'paper.sqlite',timeout=10)
    try:return initialize(db,mode)
    except BaseException:
        db.close()
        raise

def initialize(db,mode):
    db.executescript("""
    PRAGMA journal_mode=WAL;
    PRAGMA synchronous=FULL;
    CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(kind TEXT,key TEXT,t INTEGER,data TEXT,PRIMARY KEY(kind,key,t));
    CREATE INDEX IF NOT EXISTS times ON events(kind,t);
    CREATE TABLE IF NOT EXISTS bars(s TEXT,t INTEGER,data TEXT,PRIMARY KEY(s,t));
    """)
    if get(db,'schema') is None:
        if now()<START:raise ValueError('live clock')
        with db:
            put(db,'schema',1);put(db,'start',now());put(db,'mode',mode)
            for i,(e,p) in enumerate(PAIRS,1):
                put(db,'account'+str(i),dict(id=i,entry=e,policy=p,mode=mode,cash=1000.,equity=1000.,peak=1000.,day=0,
                    opening=1000.,daily_pnl=0.,drawdown=0.,max_dd=0.,halt=False,positions={},pending={},cooldown={},
                    commission=0.,slippage=0.,spread=0.,closed=0,rejected=0,realized=0.))
    if get(db,'schema')!=1 or get(db,'mode')!=mode:raise ValueError('state schema or execution mode changed')
    for i,a in enumerate(accounts(db),1):
        if a is None or a['cash']< -1e-7:raise ValueError('missing account')
        if a['id']!=i or (a['entry'],a['policy'])!=PAIRS[i-1] or a['mode']!=mode:raise ValueError('account identity')
        if not math.isclose(a['equity'],a['cash']+sum(p['qty']*p['mark'] for p in a['positions'].values()),abs_tol=1e-6):
            raise ValueError('equity reconciliation failed')
        expected=1000+a['realized']-sum(p['qty']*p['price']+p['entry_fee'] for p in a['positions'].values())
        if abs(a['cash']-expected)>1e-6:raise ValueError('cash reconciliation failed')
    return db
def get(db,k,default=None):
    row=db.execute('SELECT v FROM kv WHERE k=?',(k,)).fetchone()
    return json.loads(row[0]) if row else default
def put(db,k,v):db.execute('INSERT OR REPLACE INTO kv VALUES (?,?)',(k,dumps(v)))
def accounts(db):return [get(db,'account'+str(i)) for i in range(1,7)]
def event(db,kind,key,t,v):
    return db.execute('INSERT OR IGNORE INTO events VALUES(?,?,?,?)',(kind,key,int(t),dumps(v))).rowcount
def tail(db,kind,n=100,key=None):
    sql='SELECT data FROM events WHERE kind=?'+(' AND key=?' if key is not None else '')+' ORDER BY t DESC LIMIT ?'
    return [json.loads(a[0]) for a in db.execute(sql,[kind]+([str(key)] if key is not None else [])+[n])]
def accept(db,s,row,clock):
    t=int(row['open_time'])
    if s not in SYMS or t<START or t%MIN or t+MIN>clock or row['close_time']!=t+MIN-1:return False
    o,h,l,c,v,q,b,n=[row[k] for k in 'open high low close volume quote_asset_volume taker_buy_volume number_of_trades'.split()]
    if not (0<l<=min(o,c)<=max(o,c)<=h and 0<=b<=v and q>=0 and n>=0 and all(map(math.isfinite,[o,h,l,c,v,q,b,n]))):return False
    row['taker_sell_volume']=v-b
    added=bool(db.execute('INSERT OR IGNORE INTO bars VALUES(?,?,?)',(s,t,dumps(row))).rowcount)
    if added and t<get(db,'export:candles',START):put(db,'export:candles',t//3600000*3600000)
    return added
def bars(db,s,left,right):
    if left<START:raise ValueError('lock')
    return [json.loads(x[0]) for x in db.execute('SELECT data FROM bars WHERE s=? AND t>=? AND t<? ORDER BY t',(s,left,right))]
def export(db,home=HOME,days=120):
    import pandas as pd
    if days<90 or shutil.disk_usage(home).free<2**30:raise ValueError('storage guard')
    cut=(now()-180000)//3600000*3600000
    for typ in ['candles','quotes','features','predictions','signals','quality']:
        key='export:'+typ
        prev=get(db,key,START)
        if typ=='candles':rows=db.execute('SELECT s,t,data FROM bars WHERE t>=? AND t<? ORDER BY t',(prev,cut))
        else:rows=db.execute('SELECT key,t,data FROM events WHERE kind=? AND t>=? AND t<? ORDER BY t',(typ,prev,cut))
        batch=[];hour=None
        def flush():
            if not batch:return
            path=home/typ/str(hour//24)/(str(hour)+'.parquet')
            path.parent.mkdir(parents=True,exist_ok=True)
            tmp=path.with_suffix('.tmp')
            pd.DataFrame(batch).to_parquet(tmp,index=False,compression='zstd')
            os.replace(tmp,path)
        for s,t,d in rows:
            if t//3600000!=hour:flush();batch=[];hour=t//3600000
            batch.append({**json.loads(d),'key':s,'t':t,'schema_version':1})
        flush()
        with db:put(db,key,cut)
        for p in (home/typ).glob('*/*.parquet'):
            if int(p.stem)*3600000<cut-days*DAY:p.unlink()
    with db:
        db.execute('DELETE FROM bars WHERE t<?',(cut-days*DAY,))
        db.execute("DELETE FROM events WHERE kind IN ('quotes','features','quality') AND t<?",(cut-3*DAY,))
def logger(home=HOME):
    log=logging.getLogger('paperlab')
    log.setLevel(logging.INFO)
    if not log.handlers:log.addHandler(RotatingFileHandler(home/'quality/service.log',maxBytes=2**20,backupCount=5,encoding='utf8'))
    return log

