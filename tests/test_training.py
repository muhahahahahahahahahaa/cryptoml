import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from ml.training.config import *
from ml.training.prediction_store import *
from ml.training.fold_runner import normalize,indices
from ml.training.trainer import logistic_input
from ml.training.checkpoint import atomic_json,valid
from ml.models.factory import model
from ml.evaluation.metrics import metrics
from ml.evaluation.comparison import paired
from ml.feature_selection import select
from ml.walk_forward import split

class Training(unittest.TestCase):
    def setUp(self):
        self.x=np.arange(24.).reshape(12,2)
        self.y=np.arange(12)%3
        self.p=np.ones((12,3))/3
        self.fold=("x",0,10,20)
    def test_mapping(self): self.assertEqual(CLASSES,("TP_FIRST","SL_FIRST","TIMEOUT"))
    def test_order(self):
        class A:
            classes_=[2,0,1]
            def predict_proba(self,x): return [[.1,.2,.7]]
        np.testing.assert_allclose(probabilities(A(),None),[[.2,.7,.1]])
    def test_sum(self):
        with self.assertRaises(ValueError): validate(self.p*2)
    def test_dummy(self):
        m=model("dummy").fit(self.x,self.y)
        np.testing.assert_allclose(probabilities(m,self.x),self.p)
    def test_impute(self):
        x=np.array([[1.],[np.nan],[3.]])
        self.assertEqual(logistic_input(x,np.array([[90.]]))["median"][0],2)
    def test_scale(self):
        x=self.x.copy()
        logistic_input(x,self.x.copy())
        np.testing.assert_allclose(x.std(0),1.)
    def test_selection(self):
        x=pd.DataFrame({"rsi_14":np.arange(12.),"adx_14":np.arange(12.)})
        self.assertEqual(select(x)[0].selected.sum(),1)
    def test_purge(self):
        self.assertTrue(split(np.array([9]),np.array([10]),self.fold)[2][0])
    def test_no_inner(self):
        self.assertIsNone(model("xgboost").get_params().get("early_stopping_rounds"))
    def test_outer(self): self.assertFalse(split(np.array([10]),np.array([11]),self.fold)[0][0])
    def test_lock(self):
        with self.assertRaises(ValueError): split(np.array([0]),np.array([1]),("x",0,1,CFG.lock+1))
    def test_weights(self):
        np.testing.assert_allclose(normalize(np.array([1.,3.])),[.5,1.5])
    def test_metrics(self):
        r,*_=metrics(self.y,self.p)
        self.assertAlmostEqual(r["log_loss"],np.log(3))
        self.assertAlmostEqual(r["brier"],2/3)
    def test_absent(self):
        r,cls,_=metrics(self.y*0,self.p)
        self.assertTrue(np.isnan(cls[2]["auc"]))
    def test_paired(self):
        self.assertEqual(paired(np.arange(12),np.ones(12),10)["lo_7d"],1.)
    def test_future(self):
        a=logistic_input(self.x.copy(),self.x.copy())
        b=logistic_input(self.x.copy(),self.x*100)
        np.testing.assert_equal(a,b)
    def test_restore(self):
        with tempfile.TemporaryDirectory() as t,patch("ml.training.checkpoint.BASE",Path(t)):
            self.assertFalse(valid("test","x"))
    def test_repro(self):
        def run(): return model("logistic").fit(self.x,self.y).predict_proba(self.x)
        np.testing.assert_allclose(run(),run())
    def test_atomic(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"m"
            atomic_json(p,dict(x=1))
            with self.assertRaises(ValueError): atomic_json(p,dict(x=np.nan))
            self.assertEqual(load(p)["x"],1)
    def test_duplicate(self):
        r=pd.DataFrame(dict(sample_id=["x","x"]))
        with self.assertRaises(ValueError): check_oof(r,self.fold)
    def fixture(self,edit=None):
        y=pd.DataFrame(dict(candidate_id=["a","b","c"],symbol="A",market="spot",direction="long",
            decision_time=[1,3,10],entry_time=[2,4,11],label_end_time=[2,5,12],primary="TIMEOUT",
            barrier_config_id=PRIMARY,strategy_id="baseline",timeframe="15m",eligible=True))
        files=[y,pd.DataFrame(dict(row=[0,1,2],role=[1,1,2])),
            pd.DataFrame(dict(row=[0,1],uniqueness=[1.,.5])),
            pd.DataFrame(dict(decision_time=[1,3,10],comparable=[False,True,True]))]
        if edit: edit(files)
        ref=dict(targets="x",folds="y",weights="z",masks="a",symbol="A",market="spot",direction="long")
        with patch("pandas.read_parquet",side_effect=files),patch.object(Path,"exists",return_value=True):
            return indices(ref,self.fold,True)
    def test_symbol(self):
        with self.assertRaises(ValueError): self.fixture(lambda f:f[0].__setitem__("symbol","B"))
    def test_market(self):
        with self.assertRaises(ValueError): self.fixture(lambda f:f[0].__setitem__("market","futures"))
    def test_weight_order(self):
        with self.assertRaises(ValueError): self.fixture(lambda f:f[2].__setitem__("row",[1,0]))
    def test_match(self):
        tr,va,w,_=self.fixture()
        self.assertEqual((tr.tolist(),va.tolist(),w.tolist()),([1],[2],[.5]))
    def test_original(self):
        copy=self.x.copy()
        model("logistic").fit(self.x,self.y)
        np.testing.assert_equal(self.x,copy)
