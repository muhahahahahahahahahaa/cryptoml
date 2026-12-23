import unittest,tempfile
from pathlib import Path
import pandas as pd
import numpy as np
from ml.targets import supervised,REG
from ml.leakage_audit import keys,exact
from ml.config import PRIMARY
from ml.resume_datasets import reusable,digest,pending,commit
from strategies.config import Experiment

def sample():
    f = pd.DataFrame(dict(decision_time=[100,200,300],label=[1,0,None],entry_time=[101,201,301],
                       exit_time=[110,210,310],signal_time=[99,199,299],exit_reason=["tp","timeout","ambiguous"]))
    return f.assign(symbol="A",market="spot",direction="long",strategy_id="baseline",timeframe="15m",
                    barrier_config_id=PRIMARY,candidate_id="id",**{k:1. for k in REG})

def make(f):
    return supervised(f,np.array([100,200,300]),"spot","A",1,Experiment())

class Dataset(unittest.TestCase):
    def test_exact(self): exact(np.array([100,200,300]),sample())
    def test_unmatched(self):
        with self.assertRaises(ValueError): exact(np.array([1,2,3]),sample())
    def test_duplicate(self):
        with self.assertRaises(ValueError): make(sample().assign(decision_time=100))
    def test_direction(self):
        with self.assertRaises(ValueError): make(sample().assign(direction="short"))
    def test_market(self):
        with self.assertRaises(ValueError): make(sample().assign(market="futures"))
    def test_timeout(self): self.assertEqual(make(sample()).primary[1],"TIMEOUT")
    def test_ambiguous(self): self.assertTrue(pd.isna(make(sample()).net_return[2]))
    def test_entry(self):
        with self.assertRaises(ValueError): make(sample().assign(entry_time=1))
    def test_original(self):
        f = sample()
        make(f)
        pd.testing.assert_frame_equal(f,sample())
    def test_resume(self):
        with tempfile.TemporaryDirectory() as t:
            a = Path(t)/"key"
            a.write_text("v1")
            j = dict(signature=1,files={str(a):digest(a)})
            self.assertTrue(reusable(j,1))
            self.assertFalse(reusable(j,2))
            a.write_text("v2")
            self.assertFalse(reusable(j,1))
    def test_rollback(self):
        with tempfile.TemporaryDirectory() as t:
            a = Path(t)/"key"
            a.write_text("old")
            stage = pending([a,Path(t)/"bad"])
            stage[0][0].write_text("new")
            with self.assertRaises(OSError): commit(stage)
            self.assertEqual(a.read_text(),"old")
