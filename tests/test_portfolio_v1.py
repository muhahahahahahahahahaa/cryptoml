import unittest
import numpy as np
from backtesting.config import Risk,asdict
from backtesting.execution import simulate,size

class EventTests(unittest.TestCase):
    def setUp(self):
        self.x=np.tile(np.array([100,100,100,100,100000,100,100,100,0.]),(1440,1))
        self.filters=np.tile([.01,.001,.001,5.],(14,1))

    def sim(self,a=0,d=1,events=None,**params):
        if events is None:events=[[2,a,d,.01,202006,.15]]
        c=np.array(list(asdict(Risk(**params)).values()),float)
        t,b,r=simulate([self.x]*14,np.array(events,float),self.filters,c,0,len(self.x))
        self.assertAlmostEqual(1000+t[:,19].sum(),b[-1,0])
        self.assertAlmostEqual(b[-1,0],b[-1,1])
        self.assertTrue(np.allclose(b[:,0],b[:,1:4].sum(1)))
        return t,b,r

    def test_stop_target(self):
        self.x[4,1:3]=103,98
        self.assertEqual(self.sim()[0][0,20],6)
        self.assertEqual(self.sim(optimistic=True)[0][0,20],7)

    def test_cash_and_lev(self):
        t,_,_=self.sim()
        self.assertAlmostEqual(t[0,11],100*t[0,6])
        self.assertAlmostEqual(t[0,14],.0008*t[0,6]*100)
        self.assertEqual(t[0,20],3)
        self.assertEqual(t[0,2]-t[0,1]+1,240)
        a=self.sim(7)[0][0]
        b=self.sim(7,leverage=3)[0][0]
        self.assertEqual(a[6],b[6])
        self.assertAlmostEqual(a[11],3*b[11])

    def test_funding(self):
        self.x[3:5,8]=.1
        for d in [1,-1]:
            t=self.sim(7,d)[0][0]
            self.assertAlmostEqual(t[17],d*.1*t[6])

    def test_short(self):
        self.x[4,2]=97
        self.assertGreater(self.sim(7,-1)[0][0,19],0)
        self.assertEqual(self.sim(0,-1)[2][0],15)
        self.x[4,7]=50
        self.assertEqual(self.sim(7,leverage=3)[0][0,20],8)

    def test_duplicate(self):
        e=[[2,0,1,.01,1,0],[2,0,1,.01,1,0],[2,7,-1,.01,1,0],[2,1,1,.01,1,0]]
        t,b,r=self.sim(events=e)
        np.testing.assert_equal(r,[0,1,2,0])
        self.assertLessEqual(t[:,11].sum(),650.01)
        self.assertEqual(self.sim(events=e,slots=1)[2][-1],5)

    def test_gaps_and_halt(self):
        self.x[4,:4]=80
        e=[[2,0,1,.01,1,0],[5,1,1,.01,1,0]]
        t,b,r=self.sim(events=e)
        self.assertEqual(t[0,20],4)
        self.assertEqual(r[1],6)
        self.x[4,:4]=0
        self.assertEqual(self.sim()[0][0,20],9)

    def test_mutation(self):
        t,b,r=self.sim()
        self.x[4,1]=120
        u,_,_=self.sim()
        np.testing.assert_equal(np.delete(t[:,3:13],5,axis=1),np.delete(u[:,3:13],5,axis=1))
        self.assertEqual(u[0,20],2)
        self.assertEqual(self.sim(events=[[1439,1,1,1,1,0]])[2][0],17)
        self.assertEqual(self.sim(latency=5)[0][0,1],7)
        self.assertEqual(self.sim(symbol=.001)[2][0],12)

    def test_resampling(self):
        from backtesting.metrics import bootstrap
        a=np.arange(80)*.0001-.004
        self.assertEqual(bootstrap(a,7,200)[0],bootstrap(a,7,200)[0])

    def test_checkpoint(self):
        from backtesting.config import atomic,load,save
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'state.json'
            save(p,dict(ok=1))
            def fail(q):
                q.write_text('incomplete')
                raise OSError()
            with self.assertRaises(OSError):atomic(p,fail)
            self.assertEqual(load(p)['ok'],1)

    def test_independent_cash(self):
        import pandas as pd
        from backtesting.engine import reconcile,DAILY,LEDGER
        t,b,_=self.sim()
        reconcile(pd.DataFrame(b,columns=DAILY),pd.DataFrame(t,columns=LEDGER),Risk(),0)
        t[0,19]+=1
        with self.assertRaises(AssertionError):
            reconcile(pd.DataFrame(b,columns=DAILY),pd.DataFrame(t,columns=LEDGER),Risk(),0)

    def test_dashboard(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from backtesting.dashboard import dashboard
        with tempfile.TemporaryDirectory() as folder,patch('backtesting.dashboard.REPORT',Path(folder)):
            dashboard({'a':dict(equity=[1000,1001])},[dict(final=1001)],[])
            html=(Path(folder)/'backtesting_dashboard.html').read_text(encoding='utf8')
            self.assertIn('"equity":[1000,1001]',html)
            self.assertNotIn('__DATA__',html)
            self.assertNotIn('https://',html)

    def test_holdout(self):
        from backtesting.config import LOCK,M,START
        from backtesting.markets import N
        self.assertEqual(START+N*M,LOCK)
        self.assertEqual(LOCK,1764547200000)
        self.assertEqual(self.sim(events=[[1440,0,1,.01,1,0]])[2][0],17)

    def test_sizing_and_minimum(self):
        a=self.sim(risk=.0025)[0][0]
        b=self.sim(risk=.005)[0][0]
        self.assertLess(a[6],b[6])
        self.assertLessEqual(b[12],5)
        self.filters[:,2]=4.3
        self.assertEqual(self.sim()[2][0],9)

    def test_repeat(self):
        a=self.sim()
        for x,y in zip(a,self.sim()):np.testing.assert_array_equal(x,y)

