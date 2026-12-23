import unittest
import tempfile
from strategy_validation.sim import *
from strategy_validation.extract import drift
from strategy_validation.performance import frequency,adjusted
from strategy_validation.decay import corr,history_gaps
from ml.calibration.engine import atomic

class ValidationTests(unittest.TestCase):
    def test_historical_percentiles(self):
        t=np.repeat(np.arange(7)*DAY,2)
        v=np.arange(len(t),dtype=float)
        c=cutoffs(t,v,2,[50,10],minimum=1)
        self.assertTrue(np.isnan(c[:2]).all())
        np.testing.assert_allclose(c[6],np.quantile([2,3,4,5],[.5,.9]))
        np.testing.assert_equal(c[6],c[7])
        v[6:]=1e9
        np.testing.assert_equal(c[:8],cutoffs(t,v,2,[50,10],minimum=1)[:8])

    def test_volatility_group(self):
        x=np.arange(10.)
        c=cutoffs(x.astype(int)*DAY,x,5,[50],1,x%2)
        self.assertAlmostEqual(c[6,0],3.)
        with self.assertRaises(ValueError):cutoffs(x[::-1],x,2,[10])

    def test_drift(self):
        x=np.arange(20.)
        self.assertEqual(drift(x,x)['psi'],0)
        self.assertAlmostEqual(drift(x,x+1)['wasserstein'],1)
        self.assertEqual(drift(x,np.array([np.nan,1.]))['missing'],.5)
        self.assertNotIn('psi',drift(x,np.full(4,np.nan)))

    def test_regimes(self):
        a,b,c=regime(np.array([-.03,0,.03]),np.array([.02,.01,.005]),np.ones(3,bool))
        np.testing.assert_equal(a,[-1,0,1])
        np.testing.assert_equal(b,[True,True,False])

    def test_empty(self):
        a=np.array([],float)
        q=frequency(a,a,START)
        self.assertEqual(q['active_days'],0)
        self.assertEqual(q['max_trade_idle_days'],(LOCK-START)/DAY)
        self.assertTrue(np.isnan(corr(a,a)))

    def test_selection_purge(self):
        cut=edges()[3]
        n=(LOCK-START)//DAY
        eq=np.cumprod(1+np.tile([.002,-.0002],n)[:n])*1000
        b=pd.DataFrame({'equity':eq})
        entries=(np.arange(10,390,3)*1440)
        l=pd.DataFrame(dict(entry=entries,exit=entries+5,net=3.,commission=.1,spread=.1,slippage=.1))
        data={'A':(l,b)}
        self.assertEqual(choose(data,edges()[1],False)[1],'cash')
        for rolling in [True,False]:
            old=choose(data,cut,rolling)
            self.assertEqual(old[1],'A')
            b.loc[(cut-START)//DAY-1:,'equity']=1
            l.loc[len(l)]=[(cut-START)//M-2000,(cut-START)//M+1,-1e8,1.,1.,1.]
            self.assertEqual(old,choose(data,cut,rolling))

    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'a.parquet'
            commit(p,pd.DataFrame({'a':[1]}),'abc')
            self.assertTrue(valid(p,'abc'))
            with self.assertRaises(ValueError):valid(p,'other')
            p.write_bytes(b'cut')
            with self.assertRaises(ValueError):valid(p,'abc')

    def test_causal_lock(self):
        self.assertEqual(START+M*N,LOCK)
        self.assertEqual(edges()[-1],1764547200000)
        e=np.array([[N,0,1,.02,202506,.1]])
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(ValueError):execute(Path(temp),'A',e,Risk(),'test')

    def test_accounting_funnel(self):
        b=pd.DataFrame(dict(cash=[1000.],equity=[1000.],reserved=[0.],unrealized=[0.]))
        self.assertEqual(reconcile(b,pd.DataFrame(),Risk(),0),0)
        with self.assertRaises(AssertionError):reconcile(b.assign(cash=900.),pd.DataFrame(),Risk(),0)
        f=pd.DataFrame(dict(decision_time=[START,START+DAY],asset=[0,1],risk=[.01,.02],fold=[202006]*2,logistic=[.101,.10]))
        self.assertEqual(len(events(f,f.logistic>.1)),1)

    def test_reproducible(self):
        r=np.random.default_rng(2).normal(0,.01,200)
        np.testing.assert_equal(adjusted(r,7),adjusted(r,7))

