import unittest,tempfile,asyncio
from unittest.mock import patch,AsyncMock
from paperlab.engine import *
from paperlab.market import Public,parse,candle,merge,backoff
from paperlab.models import registry,TARGET
from backend.routes import paper_v1 as api
from fastapi import FastAPI
from fastapi.testclient import TestClient
S=SYMS[0]
T=START+5*DAY
RULES=dict(step=.001,tick=.01,min_price=.01,max_price=1e6,min_value=5,max_value=1e7,min_qty=.001,max_qty=1e5)
Q=dict(ask=100.,bid=99.98,ask_qty=4.,bid_qty=10.,spread=.02,time=T+MIN,update=1)
def raw(t):return [t,100,101,99,100,10,t+MIN-1,1000,10,5]
def bar(t):return candle(raw(t),t+MIN,'mock')
class Paper(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.home=Path(self.tmp.name)
        self.db=connect(self.home)
        self.a=accounts(self.db)[4]
        self.r=dict(decision_timestamp=T,entry_valid_until=T+MIN+5000,maximum_holding_minutes=240,reference_price=100.,atr=1.)
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def enter(self,t=T+MIN):
        return fill(self.db,self.a,S,self.r,Q,RULES,1e5,t)
    def test_single_writer(self):
        with writer(self.home),self.assertRaises(OSError):
            with writer(self.home):pass
    def test_duplicate_closed(self):
        for t,ok in [(T+MIN-1,False),(T+MIN,True),(T+MIN,False)]:self.assertEqual(accept(self.db,S,bar(T),t),ok)
    def test_lock(self):
        with self.assertRaises(ValueError):bars(self.db,S,START-1,T)
        with self.assertRaises(ValueError):asyncio.run(Public(None).recover(self.db,S,START-MIN,START))
    def test_rest(self):
        p=Public(None);p.request=AsyncMock(return_value=[raw(T)])
        self.assertEqual(asyncio.run(p.recover(self.db,S,T,T+MIN)),1)
        self.assertEqual(asyncio.run(p.recover(self.db,S,T,T+MIN)),0)
    def test_order(self):
        self.assertIs(merge(Q,dict(update=0)),Q)
        self.assertLess(backoff(1),backoff(4))
        k=dict(zip('t o h l c v T q n V'.split(),raw(T)),x=False,i='1m')
        self.assertIsNone(parse(dict(data=dict(s=S,E=T,k=k)),T)[2])
    def test_causal(self):
        h=[(T-30*DAY,i) for i in range(500)]
        self.assertEqual(threshold(h+[(T,10000)],T)[0],np.quantile(np.arange(500),.995))
        self.assertIsNone(threshold(h[:-1],T)[0])
    def test_sizing(self):
        self.assertTrue(self.enter())
        self.assertLessEqual(self.a['positions'][S]['risk'],5)
        self.assertEqual(accounts(self.db)[0]['cash'],1000)
        self.assertEqual(plan(self.db,self.a,S,self.r,Q,RULES,1e5,T,T)[1],'already held')
    def test_expiration(self):
        self.assertFalse(self.enter(T))
        self.assertTrue(self.enter(T+MIN+5001))
        self.assertEqual(self.a['rejected'],1)
    def test_bid_fee(self):
        self.enter();p=self.a['positions'][S]
        quote_exit(self.db,self.a,S,T+MIN+1,Q|dict(bid=104.),RULES)
        self.assertAlmostEqual(self.a['cash'],1000+p['qty']*(4-204*.0005))
        self.assertGreater(self.a['spread'],0)
    def test_exits(self):
        p=dict(stop=99,target=101,deadline=T+MIN)
        self.assertEqual(minute_exit(p,bar(T)),(99,'SL'))
        self.assertEqual(minute_exit(p,bar(T)|dict(low=100)),(101,'TP'))
        self.assertEqual(minute_exit(p,bar(T)|dict(low=100,high=100)),(100,'TIMEOUT'))
    def test_resume(self):
        self.enter()
        with self.db:put(self.db,'account5',self.a)
        db=connect(self.home)
        try:
            a=accounts(db)[4]
            recover_positions(db,a,T+DAY,{S:RULES})
            self.assertTrue(a['positions'][S]['unresolved'])
            with db:put(db,'account5',a|dict(cash=1))
        finally:db.close()
        with self.assertRaises(ValueError):connect(self.home)
    def test_wake(self):
        put(self.db,'through',T)
        for _ in range(2):missed(self.db,T+STEP*3+1)
        self.assertEqual(len(tail(self.db,'missed')),2)
        self.assertFalse(tail(self.db,'entries'))
    def test_api(self):
        app=FastAPI();app.include_router(api.router)
        with patch.object(api,'FILE',self.home/'paper.sqlite'),TestClient(app) as c:
            self.assertEqual(len(c.get('/api/paper/accounts').json()['data']),6)
            self.assertEqual(c.post('/api/paper/accounts').status_code,405)
            with c.websocket_connect('/api/paper/ws') as ws:self.assertTrue(ws.receive_json()['paper_only'])
    def test_features(self):
        f=pd.DataFrame([bar(T+i*MIN) for i in range(480)])
        e=Engine(S)
        with self.assertRaises(ValueError):e.push(f,T)
        x=e.push(f,T+DAY)
        b=Engine(S)
        y=pd.concat([b.push(f.iloc[i:i+240],T+DAY) for i in [0,240]],ignore_index=True)
        pd.testing.assert_frame_equal(x,y,rtol=1e-9,atol=1e-11)
        self.assertTrue(b.fresh())
        b.push(pd.DataFrame([bar(T+500*MIN)]),T+DAY)
        self.assertFalse(b.fresh())
    def test_registry(self):
        from paperlab.models import CLASSES,check
        with self.assertRaises(ValueError):check(['bad-column'])
        with patch('paperlab.models.code',return_value='bad'),self.assertRaises(Exception):registry()
        for m,j in registry().values():
            self.assertEqual(list(j['classes']),list(CLASSES))
            self.assertEqual(j['barrier'],TARGET)
            self.assertLess(j['cutoff'],1764547200000)

    def test_reconnect(self):
        from paperlab import service
        from types import SimpleNamespace
        from contextlib import asynccontextmanager
        halt=asyncio.Event()
        attempts=[]
        @asynccontextmanager
        async def socket(*a,**kw):
            attempts.append(1)
            if len(attempts)==2:halt.set()
            raise ConnectionError('mock outage')
            yield
        client=SimpleNamespace(offset=0,sync=AsyncMock(),request=AsyncMock())
        options=SimpleNamespace(stage='collect',mode='observed',retention=120,seconds=2)
        cover={s:dict(until_ms=T,missing=0) for s in SYMS}
        with patch.object(service,'repair',AsyncMock(return_value=cover)),patch.object(service,'wsconnect',socket),patch.object(service,'backoff',return_value=0),patch.object(service,'rules',return_value={}),patch.object(service,'bars',return_value=[bar(T-MIN)]),patch.object(service,'export'),patch.object(service,'now',return_value=T):
            asyncio.run(service.stream(client,self.db,Live({},'collect'),self.home,options,halt))
        for handler in service.logger(self.home).handlers[:]:
            handler.close();service.logger(self.home).removeHandler(handler)
        self.assertEqual(get(self.db,'status')['reconnects'],2)
    def test_baseline_recovery(self):
        self.a['mode']='baseline'
        self.assertTrue(fill(self.db,self.a,S,self.r,Q|dict(open=100),RULES,1e5,T+MIN))
        accept(self.db,S,bar(T+MIN)|dict(low=96,quote_asset_volume=1e6),T+2*MIN)
        recover_positions(self.db,self.a,T+2*MIN,{S:RULES})
        self.assertEqual(tail(self.db,'trades')[0]['reason'],'SL')
        self.assertFalse(self.a['positions'])
    def test_shadow_inference(self):
        from paperlab.models import infer
        for pair in registry().values():
            data=dict.fromkeys(COLUMNS,np.nan)
            data.update(close=100,atr_14=1,rsi_14=45,ema_20=100)
            out=infer(pair,pd.DataFrame([data]))
            self.assertAlmostEqual(sum(out['calibrated']),1.)
            self.assertAlmostEqual(sum(out['raw']),1.,places=5)
            with self.assertRaises(KeyError):infer(pair,pd.DataFrame([data]).drop(columns=pair[1]['columns'][0]))

    def test_decision_batch(self):
        from types import SimpleNamespace
        live=Live(registry(),'paper')
        ac=accounts(self.db)
        for s in SYMS:
            live.engines[s]=SimpleNamespace(ready=lambda:True)
            v=dict.fromkeys(COLUMNS,np.nan)
            v.update(close=100,atr_14=1,rsi_14=45,ema_20=100,close_time=T-1)
            live.frames[s]=pd.DataFrame([v])
        with patch('paperlab.engine.now',return_value=T+500):
            for _ in range(2):
                live.decide(self.db,ac,T,{s:Q|dict(received=T,event_time=T) for s in SYMS},
                    dict.fromkeys(SYMS,RULES),dict.fromkeys(SYMS,bar(T-MIN)),0)
        self.assertEqual(len(tail(self.db,'predictions')),14)
        self.assertEqual(len(tail(self.db,'signals')),42)
        self.assertTrue(all(v['decision']=='WARMING_UP' for v in tail(self.db,'signals') if v['entry_policy']=='E3'))

