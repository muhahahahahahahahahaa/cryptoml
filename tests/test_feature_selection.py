import unittest
import pandas as pd
import numpy as np
from ml.feature_selection import select
from ml.feature_registry import transform
from ml.preprocessing import fit,apply

class Selection(unittest.TestCase):
    def setUp(self):
        self.f = pd.DataFrame(dict(rsi_14=np.arange(100.),adx_14=np.arange(100.)*2,
                                   hammer=[1]+[np.nan]*99,return_1=1.,oi_change_1=np.nan))
        self.s = select(self.f)[0].set_index("feature")
    def test_corr(self): self.assertEqual(self.s.loc["adx_14","reason"],"correlated")
    def test_constant(self): self.assertFalse(self.s.loc["return_1","selected"])
    def test_rare(self): self.assertTrue(self.s.loc["hammer","selected"])
    def test_oi(self): self.assertTrue(self.f.oi_change_1.isna().all() and not self.s.loc["oi_change_1","selected"])
    def test_impute(self):
        a = self.f[["rsi_14"]]
        self.assertEqual(apply(a*float("nan"),fit(a),True).iloc[0,0],49.5)
    def test_scale(self):
        a = self.f[["rsi_14"]]
        self.assertAlmostEqual(apply(a,fit(a),scale=True).rsi_14.mean(),0)
    def test_chunks(self):
        a = self.f.assign(close=5,ema_20=3)
        pd.testing.assert_frame_equal(transform(a),pd.concat([transform(a[:3]),transform(a[3:])]))
