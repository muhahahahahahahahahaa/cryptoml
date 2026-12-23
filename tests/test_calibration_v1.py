import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
from ml.calibration.core import *
from ml.calibration.engine import atomic, checked, save, sha, joined, compute
from ml.training.prediction_store import check_oof
from risk.trade_costs import costs as historical


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.p=np.random.default_rng(7).dirichlet(np.ones(3),180)
        self.y=np.arange(180)%3
        self.history=pd.DataFrame(self.p,columns=PROBS)
        self.history['y']=self.y
        self.history['risk']=.01
        self.history['gross_return']=np.choose(self.y,[.021,-.012,.004])
        self.history['net_return']=self.history.gross_return-.0015
        self.history['decision_time']=np.arange(180)
        self.history['label_end_time']=np.arange(180)+5

    def test_methods_order_and_chunks(self):
        self.assertEqual(tuple(CLASSES),('TP_FIRST','SL_FIRST','TIMEOUT'))
        for method,fn in zip(METHODS,fit(self.p,self.y)):
            with self.subTest(method=method):
                q=fn(self.p)
                validate(q)
                np.testing.assert_allclose(q,np.vstack([fn(self.p[:80]),fn(self.p[80:])]))
                if method in ('raw','temperature'):
                    np.testing.assert_equal(q.argmax(1),self.p.argmax(1))

    def test_invalid(self):
        for a in [[1,1,1],[0,0,np.nan],[0,np.inf,1],[-1,1,1]]:
            with self.assertRaises(ValueError): validate(np.array([a]))
        validate(normalize([[.1,.2,.8]]))

    def test_future_outcomes_and_thresholds(self):
        h=earlier(self.history,150)
        self.assertEqual(h.label_end_time.max(),149)
        f=self.history.iloc[150:].reset_index(drop=True).copy()
        a,cut=compute(f,h,'spot_long','raw')
        f['gross_return']=100
        f['net_return']=-100
        f['y']=0
        b,new=compute(f,h,'spot_long','raw')
        pd.testing.assert_frame_equal(a.filter(regex='expected|research_decision'),b.filter(regex='expected|research_decision'))
        self.assertEqual(cut,new)
        with self.assertRaises(ValueError): earlier(self.history,CFG.lock)

    def test_execution(self):
        for side in (1,-1):
            x=np.array([101.,99.])
            g=side*(x-100)/100
            funding=np.full(2,.0002*side)
            h=historical(np.ones(2)*100,x,side,np.ones(2)*99,funding,C)
            pay=np.tile(g[:,None],(1,3))
            q=forecast(self.p[:2],pay,funding,np.full(2,.01),side)
            np.testing.assert_allclose(q['expected_net_return'],h['net_return'])
            np.testing.assert_allclose(q['expected_net_r'],h['net_r_multiple'])
            f=self.history.copy()
            gross=f.gross_return.to_numpy()
            f['net_return']=gross-sum(costs(gross,side))-funding[0]
            r,fee=execution(f,np.array([.02]),side,False)
            self.assertAlmostEqual(r[0,2],.008)
            self.assertAlmostEqual(fee,funding[0])
        with self.assertRaises(ValueError): execution(self.history,np.ones(1),-1,True)

    def test_abstain(self):
        masks=policies(np.array([-1.,1.]),np.ones(2),np.ones(5),np.array([True,False]),[.1])
        self.assertFalse(masks['no_trade'].any())
        self.assertFalse(masks['positive'].any())

    def test_missing_duplicate_lock(self):
        f=pd.DataFrame(dict(sample_id=['a','a'],decision_time=[1,1],label_end_time=[2,2],
                         actual_class=['TP_FIRST']*2,barrier_config_id=[C.name]*2))
        with self.assertRaises(ValueError): check_oof(f,('x',0,1,3))
        with self.assertRaises(ValueError): check_oof(f,('x',0,1,CFG.lock+1))
        with self.assertRaises(ValueError): joined(f,pd.DataFrame(columns=['decision_time']))

    def test_checkpoint_and_rollback(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'x.parquet'
            atomic(p,lambda q:q.write_bytes(b'abc'))
            save(p.with_suffix('.json'),dict(signature='a',sha=sha(p)))
            def fail(q):
                q.write_bytes(b'bad')
                raise OSError()
            with self.assertRaises(OSError): atomic(p,fail)
            self.assertTrue(checked(p,'a'))
            with self.assertRaises(ValueError): checked(p,'b')
            p.write_bytes(b'changed')
            with self.assertRaises(ValueError): checked(p,'a')

    def test_matched_alignment(self):
        from ml.calibration.reports import align
        a=self.history.assign(symbol='BTC')
        align(a,a.copy())
        with self.assertRaises(ValueError): align(a,a.iloc[::-1])
        with self.assertRaises(ValueError): align(a,a.iloc[:-1])

    def test_dashboard_consistency(self):
        import json, gzip, base64
        from ml.calibration.dashboard import payload
        a=pd.DataFrame(dict(policy=['all'],model=['catboost'],target=['TP_FIRST'],net=[.002],fold=['2024-06']))
        tables={k:a for k in ['fold','bins','policies','strategy','deciles']}
        out=json.loads(gzip.decompress(base64.b64decode(payload(tables))))
        for table in out.values():
            self.assertEqual(table['data'][0][table['columns'].index('net')],.002)

    def test_metrics_and_synchronized_blocks(self):
        from ml.calibration.metrics import bootstrap,discrimination,DAY
        from sklearn.metrics import roc_auc_score,average_precision_score
        y=self.y==1
        x=self.p[:,1].round(1)
        np.testing.assert_allclose(discrimination(x,y),[roc_auc_score(y,x),average_precision_score(y,x)])
        t=np.repeat(np.arange(180),2)*DAY
        for size in (1,7,28):
            self.assertEqual(tuple(bootstrap(t,np.tile([1.,-1.],180),t>=0,size,0,180*DAY)),(0.,0.))

    def test_artifact_accounting(self):
        from ml.calibration.validate_artifacts import audit_batch
        f=self.history.iloc[150:].reset_index(drop=True).copy()
        a,_=compute(f,earlier(self.history,150),'spot_long','raw')
        audit_batch(a,1,200)
        a.loc[0,'raw_expected_net_return']+=.01
        with self.assertRaises(AssertionError): audit_batch(a,1,200)

