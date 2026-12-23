import unittest,tempfile,copy
from pathlib import Path
from unittest.mock import patch
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.routes import paper_v1 as api
from backend.routes.lineage import TF,dependency
from backend.routes.readiness import reference,diagnose,score_info
from paperlab.state import connect,accounts,get,put,event,START,DAY,MIN,SYMS
from paperlab.features import Engine,pd
from paperlab.market import candle
from auditlab.replay import raw,DEV
from auditlab.compare import errors
S=SYMS[0]
T=START+120*DAY
class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.db=connect(Path(self.tmp.name))
        self.models,self.deps=reference()
        self.h=dict(heartbeat=T,connected=True,fresh=True,stage='paper',progress={S:dict(ready=True,counts={tf:550 for tf in TF},fresh=True,required=503)},thresholds={'M0':{'cut':self.models['M0']['threshold']},'M3':{'cut':None}})
        vals={d['feature']:1 for d in self.deps};vals.update(close_time=T-1,close=100,atr_14=1)
        with self.db:
            put(self.db,'features:'+S,dict(values=vals))
            put(self.db,'markets',{S:dict(received=T,event_time=T)})
            put(self.db,'filters',{S:dict(tick=.01)})
            put(self.db,'status',self.h)
            put(self.db,'models',self.models)
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def state(self,m=None):
        return diagnose(self.db,T,self.h,self.models if m is None else m,accounts(self.db),S)['symbols'][S]
    def test_dependencies(self):
        self.assertEqual(len(self.deps),266)
        self.assertEqual([sum(d[k] for d in self.deps) for k in ['M0','M3']],[184,187])
        self.assertEqual(dependency('tf4h_resistance_1')['min_bars'],19)
        self.assertEqual(dependency('ema_200')['min_bars'],200)
        self.assertEqual(dependency('tf1h_bullish_bos')['confirmation_bars'],3)
        self.assertFalse(any(d['exact_503'] for d in self.deps))
    def test_independent(self):
        s=self.state({'M0':self.models['M0']})
        self.assertEqual(s['entries']['E1']['status'],'SHADOW_ONLY')
        self.assertEqual(s['entries']['E3']['status'],'BLOCKED')
        self.assertFalse(s['entries']['E3']['threshold_ready'])
        self.assertEqual(self.state()['entries']['E3']['status'],'INSUFFICIENT_HISTORY')
    def test_guard(self):
        self.h['progress'][S]['counts']['4h']=125
        self.h['progress'][S]['required']=100
        x=self.state()
        self.assertEqual(x['frames']['4h']['remaining'],378)
        self.assertFalse(any(v['paper_candidate'] for v in x['accounts']))
        self.assertEqual(x['entries']['E1']['status'],'WARMING_UP')
        self.assertEqual(x['entries']['E3']['estimated_ms'],(int(np.ceil(x['entries']['E1']['estimated_ms']/DAY))+30)*DAY)
    def test_missing_input(self):
        m=copy.deepcopy(self.models)
        m['M3']['columns'].reverse()
        self.assertFalse(self.state(m)['models']['M3']['model_ready'])
        snap=get(self.db,'features:'+S)
        del snap['values']['historical_volatility_20']
        put(self.db,'features:'+S,snap)
        self.assertEqual(self.state()['models']['M3']['status'],'BLOCKED')
        self.assertEqual(self.state()['models']['M0']['status'],'SHADOW_ONLY')
    def test_threshold_separation(self):
        def score(t,typ='predictions'):
            event(self.db,typ,'M3:'+S,t,dict(decision_timestamp=t,expected_net_r=.05,version=self.models['M3']['version']))
        for i in range(499):score(T-30*DAY+i*15*MIN)
        score(T);score(T+MIN);score(T-DAY,'bootstrap')
        self.assertFalse(score_info(self.db,T)['complete'])
        score(T-DAY)
        self.assertEqual(score_info(self.db,T)['count'],500)
        self.assertTrue(score_info(self.db,T)['complete'])
        self.h['thresholds']['M3']['cut']=.05
        self.assertEqual(self.state()['entries']['E3']['status'],'SHADOW_ONLY')
    def test_isolation(self):
        with self.assertRaises(ValueError):raw(S,DEV-MIN,DEV+MIN)
        self.h['connected']=False
        self.assertEqual(self.state()['models']['M0']['status'],'DISCONNECTED')
        self.h.update(connected=True,fresh=False)
        self.assertEqual(self.state()['market'],'DATA_STALE')
    def test_numeric(self):
        x=np.array([.3,0,np.nan])
        mask,bad,_,_=errors(x,np.array([.3+1e-6,0,0]))
        self.assertEqual(bad.tolist(),[True,False,True])
        self.assertEqual(mask.tolist(),[False,False,True])
    def test_state_and_prefix(self):
        def make(i):
            t=START+i*MIN;v=100+np.sin(i/500)
            return candle([t,v,v+1,v-1,v,10,t+MIN-1,1000,10,5],t+MIN,'test')
        f=pd.DataFrame(make(i) for i in range(3600))
        a=Engine(S);first=a.push(f.iloc[:3300],T)
        cold=Engine(S).push(f.iloc[300:3300],T)
        self.assertNotAlmostEqual(first.ema_200.iloc[-1],cold.ema_200.iloc[-1],places=9)
        f.loc[3300:,'high']+=1
        prefix=Engine(S).push(f,T).iloc[:len(first)]
        pd.testing.assert_frame_equal(first,prefix)
        a.push(f.iloc[3301:],T)
        self.assertLess(a.count['15m'],20)
        self.assertFalse(a.ready())
    def test_read_only_restart(self):
        app=FastAPI();app.include_router(api.router)
        original=accounts(self.db)
        with patch.object(api,'FILE',Path(self.tmp.name)/'paper.sqlite'),TestClient(app) as client:
            data=client.get('/api/paper/health').json()['data']['readiness']
            self.assertIn('E1',data['symbols'][S]['entries'])
            self.assertEqual(client.post('/api/paper/health').status_code,405)
        self.db.close();self.db=connect(Path(self.tmp.name))
        self.assertEqual(accounts(self.db),original)
        self.assertEqual(self.db.execute('select count(*) from events').fetchone()[0],0)

