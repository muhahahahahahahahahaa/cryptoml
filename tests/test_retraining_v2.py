import unittest,tempfile
from unittest.mock import patch
from ml.retraining.train import *
from ml.retraining.score import past,direct,archive
from ml.retraining.portfolio import policies,cutoffs,events,summary
from ml.retraining.audit import attribution
from backtesting.engine import reconcile
from backtesting.config import Risk,START,M
from backtesting.execution import LEDGER,DAILY
from ml.calibration.core import costs

class Retraining(unittest.TestCase):
    fold=list(calendar('spot'))[-1]
    def test_rolling(self):
        for k,n in [('M1',12),('M2',24),('M3',36)]:
            self.assertEqual(window(k,self.fold)[1],ms(pd.Timestamp('2025-06-01')-pd.DateOffset(months=n)))
    def test_expanding(self):
        for k in ('M0','M4'):self.assertEqual(window(k,self.fold),self.fold)
    def test_decay(self):
        w=decay(np.array([0.,365.25*DAY]),365.25*DAY)
        self.assertAlmostEqual(w[1]/w[0],2)
        self.assertAlmostEqual(w.mean(),1)
    def test_holdout(self):
        with self.assertRaises(ValueError):window('M1',('bad',1,2,CFG.lock+1))
    def test_purge(self):
        t=np.array([1,2,3,4])
        a,b,_,_=split(t,np.array([2,3,4,np.nan]),('x',1,3,5))
        self.assertEqual(a.tolist(),[True,False,False,False])
        self.assertEqual(b.tolist(),[False,False,True,False])
    def test_no_future(self):
        for col in ('net_return','exit_time','mfe_percent','label_end_time','net_r_multiple'):
            with self.assertRaises(ValueError):check([col])
    def test_feature_isolation(self):
        x=pd.DataFrame({'atr_14':np.arange(100,dtype=float),'rsi_14':np.zeros(100)})
        before=select(x.iloc[:50])[0]
        x.iloc[50:,1]=np.arange(50)
        pd.testing.assert_frame_equal(before,select(x.iloc[:50])[0])
        self.assertFalse(before.selected.iloc[1])
    def test_calibration(self):
        h=pd.DataFrame(dict(decision_time=[2],label_end_time=[4]))
        with self.assertRaises(ValueError):past([h],4)
        self.assertEqual(len(past([h],5)),1)
    def test_cost(self):
        self.assertAlmostEqual(sum(costs(np.array([0]),1))[0],.0012)
    def test_targets(self):
        self.assertEqual([target(k) for k in ['R24','N24']],['net_r_multiple','net_return'])
    def test_direct(self):
        np.testing.assert_allclose(direct(.1,'R24',.01),[.1,.001])
        np.testing.assert_allclose(direct(.001,'N24',.01),[.1,.001])
    def test_future_mutation(self):
        t=np.arange(4000)*900000
        x=np.random.default_rng(9300).normal(size=len(t))
        a=cutoffs(t,x,30,[1])
        x[3000:]=100
        np.testing.assert_equal(a[:3000],cutoffs(t,x,30,[1])[:3000])
    def test_clock(self):
        f=pd.DataFrame(dict(decision_time=START+np.arange(10)*900000,asset=0,fold=202206,risk=.01,
                            logistic=.12,cut=.11,resolved=False))
        m=dict(policies(f,'M2'))['B']
        x=events(f,m)
        np.testing.assert_array_equal(x[:,0],np.arange(10)*15)
        f.resolved=True
        np.testing.assert_equal(x,events(f,dict(policies(f,'M2'))['B']))
    def test_class_order(self):
        class Model:
            classes_=[2,0,1]
            def predict_proba(self,x):return np.array([[.3,.5,.2]])
        np.testing.assert_allclose(probabilities(Model(),None),[[.5,.2,.3]])
    def test_reconcile(self):
        l=pd.DataFrame(columns=LEDGER,dtype=float)
        b=pd.DataFrame(np.zeros((2,len(DAILY))),columns=DAILY)
        b['equity']=b['cash']=1000.
        self.assertLess(reconcile(b,l,Risk(),0),1e-6)
        b.loc[0,'equity']=0
        with self.assertRaises((AssertionError,ValueError)):reconcile(b,l,Risk(),0)
    def test_unknown(self):
        l=pd.DataFrame([dict(signal=15,asset=0,entry=16,entry_price=1.,exit_price=1.,planned_risk=.02,
                             commission=.0008,slippage=.0002,spread=.0002,qty=1)])
        with patch('ml.retraining.audit.tape',return_value=(np.ones((40,5)),np.ones(3))):
            self.assertEqual(attribution(l).trend.item(),'unknown')
    def test_checkpoint(self):
        with tempfile.TemporaryDirectory() as path:
            d=Path(path)
            self.assertFalse(verified(d,'sig'))
            save(d/'sample.json',{})
            save(d/'manifest.json',dict(signature='sig',files={'sample.json':sha(d/'sample.json')}))
            self.assertTrue(verified(d,'sig'))
            save(d/'sample.json',{'mutation':True})
            with self.assertRaises(ValueError):verified(d,'sig')
    def test_reproducible(self):
        x=np.arange(180,dtype=float).reshape(60,3)
        def fit():
            m=create(SEED).set_params(iterations=3,thread_count=1)
            return m.fit(x,np.arange(60)%3).predict_proba(x)
        np.testing.assert_allclose(fit(),fit())

