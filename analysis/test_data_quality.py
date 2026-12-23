import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from analysis.data_quality import Gate,Pipeline,NAMES,RAW,np,pd
from analysis.indicators import indicators
from analysis.chart_patterns import ChartStream
from collectors.rebuild_features_v2 import checkpoint,commit,gated

T = 1704067200000
END = 1900000000000


def sample(n=600):
    t = T+np.arange(n)*900000
    c = 100+np.sin(np.arange(n)*.4)*3+np.arange(n)*.01
    return pd.DataFrame(dict(open_time=t,open=c-.2,high=c+1,low=c-1,close=c,volume=5.,
        close_time=t+899999,quote_asset_volume=c*5,number_of_trades=3,taker_buy_volume=2.))


def calculate(f,policy="continuity"):
    return Pipeline("BTCUSDT","15m",END,policy).update(f)


class Quality(unittest.TestCase):
    def test_missing(self):
        for n in (1,4,200):
            f = sample().drop(range(100,100+n))
            a,q = calculate(f)
            self.assertEqual(q.segment.max(),2)
            self.assertTrue(q.missing_interval.iloc[100])
            self.assertTrue(a.return_5.iloc[100:105].isna().all())

    def test_independent(self):
        f = sample()
        f.loc[40,"open_time"] += 1
        f.loc[41,"close_time"] += 1
        f.loc[42,["open_time","close_time"]] = f.loc[41,["open_time","close_time"]]
        f.loc[43,["volume","number_of_trades","high"]] = [-1,-1,1]
        f.loc[44,"low"] = np.nan
        f.loc[45,"taker_buy_volume"] = 6
        q = Gate("BTCUSDT","15m",f.close_time.iloc[-1]).update(f)
        for i,k in ((40,"off_grid"),(41,"invalid_close"),(42,"duplicate"),(42,"repeated_minute"),
                    (43,"negative_volume"),(43,"invalid_ohlc"),(43,"inconsistent_trades"),
                    (44,"non_finite"),(45,"impossible_taker"),(599,"unclosed")):
            self.assertTrue(q[k].iloc[i])

    def test_flat(self):
        f = sample()
        f.loc[60:99,["open","close","high","low"]] = 100.
        f.loc[61:99,["volume","quote_asset_volume","number_of_trades","taker_buy_volume"]] = 0
        x,q = calculate(f)
        self.assertTrue(q.valid.all())
        self.assertTrue(q.flat_positive[60] and q.flat_zero[61])
        self.assertEqual(q.segment.max(),1)
        self.assertTrue(x.loc[99,["vwap_20","cmf_20","stoch_k","buy_pressure","cci_20"]].isna().all())
        self.assertEqual(calculate(f,"strict")[1].segment.max(),2)

    def test_calendar(self):
        for tf,dates in (("1M",["2024-01-01","2024-02-01","2024-03-01","2024-04-01"]),
                         ("1w",["2024-01-01","2024-01-08","2024-01-15","2024-01-22"])):
            f = sample(3)
            t = pd.to_datetime(dates,utc=True).as_unit("ms").asi8
            f["open_time"],f["close_time"] = t[:-1],t[1:]-1
            self.assertTrue(Gate("BTCUSDT",tf,END).update(f).valid.all())
            self.assertEqual(Gate("BTCUSDT",tf,END).update(f.drop(1)).segment.max(),2)

    def test_coverage(self):
        minutes = T+np.arange(45)*60000
        q = Gate("BTCUSDT","15m",END,minutes=np.delete(minutes,19)).update(sample(3))
        self.assertEqual(list(q.valid),[True,False,True])
        self.assertEqual(list(q.segment),[1,-1,2])

    def test_isolation(self):
        f = sample().drop(260)
        x,q = calculate(f)
        y,_ = calculate(f.loc[261:])
        pd.testing.assert_frame_equal(x.loc[261:],y,check_exact=True)
        self.assertTrue(x.loc[261,["return_1","ema_20","rsi_14","atr_14","adx_14","macd",
            "sma_20","support_1","swing_high"]].isna().all())
        self.assertEqual(x.obv[261],0)
        np.testing.assert_allclose(x.obv.loc[261:].diff()[1:],np.sign(y.close.diff()[1:])*5)
        self.assertTrue(x.ema_200.loc[261:459].isna().all())
        self.assertTrue(np.isfinite(x.ema_200[460]))
        a,_ = ChartStream("BTCUSDT","15m").update(gated(x,q))
        b,_ = ChartStream("BTCUSDT","15m").update(y)
        pd.testing.assert_frame_equal(a.loc[261:],b)

    def test_reference(self):
        f = sample()
        expected = indicators(f)
        x,_ = calculate(f)
        for k in NAMES:
            np.testing.assert_allclose(x[k],expected[k],rtol=1e-8,atol=1e-10,equal_nan=True,err_msg=k)

    def test_incremental(self):
        f = sample().drop(222)
        f.loc[335,"taker_buy_volume"] = 7
        x,q = calculate(f)
        for n in (37,222,335):
            p = Pipeline("BTCUSDT","15m",END)
            blocks = [p.update(f[i:i+n]) for i in range(0,len(f),n)]
            for j,target in enumerate((x,q)):
                pd.testing.assert_frame_equal(pd.concat([z[j] for z in blocks]),target,check_exact=True)
        copy = f.copy()
        copy.loc[400:,"close"] = 1
        pd.testing.assert_frame_equal(x.loc[:399],calculate(copy)[0].loc[:399])
        pd.testing.assert_frame_equal(x.loc[:399],calculate(f.loc[:399])[0])

    def test_identity(self):
        with self.assertRaises(ValueError):
            calculate(sample().assign(market="usdm"))

    def test_recovery(self):
        with tempfile.TemporaryDirectory() as folder,patch("collectors.rebuild_features_v2.ROOT",Path(folder)):
            src,dst = Path(folder)/"src",Path(folder)/"dst"
            src.write_bytes(b"original")
            def build(paths):
                paths[0].write_bytes(b"result")
                return 4
            checkpoint("sample",[dst],[src],"v1",build)
            self.assertEqual(checkpoint("sample",[dst],[src],"v1",None),4)
            dst.write_bytes(b"bad")
            checkpoint("sample",[dst],[src],"v1",build)
            self.assertEqual(dst.read_bytes(),b"result")
            tmp = Path(folder)/"tmp"
            tmp.write_bytes(b"changed")
            with self.assertRaises(OSError):
                commit([(tmp,dst,dst.stat()),(tmp,Path(folder)/"new",None)])
            self.assertEqual(dst.read_bytes(),b"result")
            self.assertEqual(src.read_bytes(),b"original")

