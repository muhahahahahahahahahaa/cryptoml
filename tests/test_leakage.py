import unittest
import numpy as np
import pandas as pd
from ml.feature_registry import check
from ml.leakage_audit import audit_clock
from ml.feature_selection import select
from ml.walk_forward import split
from ml.sample_weights import weights

class Leakage(unittest.TestCase):
    def test_forbidden(self):
        with self.assertRaises(ValueError): check(["net_return"])
    def test_alias(self):
        with self.assertRaises(ValueError): check(["rolling_net_return_90"])
    def test_future(self):
        a = pd.DataFrame(dict(symbol=["S"],market="spot",venue="binance",decision_ms=1,base_end_ms=1,base_valid=True,
                              tf30m_end_ms=1,tf30m_available_ms=2))
        with self.assertRaises(ValueError): audit_clock(a,np.array([1]),"S","spot")
    def test_mutation(self):
        t = np.arange(120)
        end = t+3
        x = pd.DataFrame(dict(rsi_14=t*1.,adx_14=np.sin(t)))
        def fit():
            i,*_ = split(t,end,("fold",0,80,100))
            return select(x.loc[i])[0],weights("uniqueness",t[i],end[i],None)
        before,u = fit()
        x.iloc[80:] = 99999.
        end[80:] += 555
        after,v = fit()
        pd.testing.assert_frame_equal(before,after)
        np.testing.assert_equal(u,v)

