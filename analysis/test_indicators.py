import unittest

import numpy as np
import pandas as pd

from analysis.indicators import indicators


class FeatureTests(unittest.TestCase):
    def setUp(self):
        x = np.arange(1., 261.)
        self.frame = pd.DataFrame(dict(open=x+0.5, high=x+2, low=x-2, close=x,
                                       volume=x*4, taker_buy_volume=x*3,
                                       quote_asset_volume=4*x*x))

    def test_no_lookahead(self):
        pd.testing.assert_frame_equal(indicators(self.frame.iloc[:210]),
                                      indicators(self.frame).iloc[:210])

    def test_values(self):
        f = indicators(self.frame)
        row = f.iloc[-1]
        self.assertAlmostEqual(row.return_1, 260/259-1)
        self.assertAlmostEqual(row.return_5, 260/255-1)
        self.assertEqual(row.body_size, 0.5)
        self.assertEqual(row.upper_wick, 1.5)
        self.assertEqual(row.lower_wick, 2)
        self.assertAlmostEqual(row.volume_ratio, 260/249.5)
        self.assertEqual(row.volume_delta, 520)
        self.assertEqual(row.buy_pressure, .75)
        self.assertEqual(row.sell_pressure, .25)
        self.assertAlmostEqual(row.atr_percent, 400/260)
        self.assertAlmostEqual(row.distance_ema_200, (260/row.ema_200-1)*100)
        self.assertAlmostEqual(row.historical_volatility_20, np.diff(np.log(np.arange(240,261))).std(ddof=1))
        self.assertEqual(row.ichimoku_span_b, 208.5)
        self.assertEqual(row.supertrend_direction, 1)
        self.assertEqual(row.supertrend, 248)
        self.assertEqual(row.mfi_14, 100)
        self.assertEqual(row.cmf_20, 0)
        self.assertAlmostEqual(row.cci_20, 9.5 / .075)

    def test_empty_volume_and_flat_price(self):
        self.frame[:] = 0
        f = indicators(self.frame)
        self.assertFalse(np.isinf(f.to_numpy()).any())
        self.assertTrue(f.buy_pressure.isna().all())
        self.assertTrue(f.volume_ratio.isna().all())
        self.assertTrue(f.cci_20.isna().all())
