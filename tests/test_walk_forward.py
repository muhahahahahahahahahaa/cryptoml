import unittest
from dataclasses import replace
import numpy as np
from ml.walk_forward import calendar,split,CFG
from ml.sample_weights import weights,uniqueness

class Walk(unittest.TestCase):
    def test_purge(self):
        train,val,p,_ = split(np.array([1,2,3]),np.array([2,3,4]),("x",1,3,5))
        self.assertEqual(train.tolist(),[True,False,False])
        self.assertTrue(p[1] and val[2])
    def test_lock(self):
        with self.assertRaises(ValueError): split(np.array([1]),np.array([2]),("x",0,1,CFG.lock+1))
    def test_calendar(self):
        for m in ["spot","futures"]:
            self.assertEqual(list(calendar(m))[-1][-1],CFG.lock)
    def test_rolling(self):
        self.assertGreater(list(calendar("spot",replace(CFG,rolling_months=24)))[-1][1],list(calendar("spot"))[0][1])
    def test_across_assets(self):
        i,j,_,_ = split(np.array([5,5]),np.array([6,7]),("x",1,5,8))
        self.assertTrue(j.all() and not i.any())
    def test_unique(self):
        n,u = uniqueness(np.array([0,1]),np.array([1,2]))
        np.testing.assert_allclose(u,[.75,.75])
    def test_classes(self):
        np.testing.assert_allclose(weights("class",None,None,np.array([1,1,2])),[.75,.75,1.5])
