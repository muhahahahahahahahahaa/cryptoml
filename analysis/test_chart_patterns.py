import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from analysis.chart_patterns import ChartConfig,ChartStream,geometry,PATTERNS,STEPS
from collectors.chart_features import generate,pq
from collectors.verify_chart import verify_one
from collectors.structure_features import commit

CFG = ChartConfig()
CASES = {
    0:[10,6,10],2:[10,6,10,6,10],4:[10,6,13,6,10],
    6:[10,8,12,10,12,8,10],8:[15,0,4,1,5,2,6],
    10:[15,0,6,1,5,2,4],12:[10,4,6,4,10,8],
    14:[10,4,10,5,10,6],15:[10,4,9,4,8,4],
    16:[10,4,9,5,8,6],17:[10,4,11,6,12,8],
    18:[10,4,8,3,6,2],19:[10,4,10,4,10,4]
}


def fixture(k):
    s = -1 if k<14 and k%2 else 1
    if 8<=k<=11:
        s = -s
    y = CASES[k-k%2 if k<14 else k]
    return [(i*6,100+s*v,s*(-1)**i,100+s*(v-3),10-i) for i,v in enumerate(y)]


def sample():
    n = 62
    t = 1704067200000+np.arange(n)*900000
    c = np.full(n,100.)
    c[38:] = 93.
    f = pd.DataFrame(dict(open_time=t,close_time=t+899999,open=c,close=c,high=c+1,low=c-1,
                          volume=10.,swing_high=0,swing_low=0,last_swing_high=np.nan,last_swing_low=np.nan))
    for j,k,price in ((16,"high",105.),(24,"low",95.),(32,"high",105.)):
        f.loc[j,k] = price
        f.loc[j+3,"swing_"+k] = 1
        f.loc[j+3,"last_swing_"+k] = price
    f.loc[38,"volume"] = 30.
    return f


def run(f,cfg=CFG):
    return ChartStream("BTCUSDT","15m",cfg).update(f)


class Shapes(unittest.TestCase):
    def test_confirm(self):
        f = sample()
        a,events = run(f)
        self.assertEqual(a.double_top.sum(),1)
        self.assertEqual(a.double_top.iat[38],1)
        self.assertEqual(events[0]["neckline"],95.)
        self.assertEqual(events[0]["formation_time"],f.close_time[35])
        self.assertEqual(events[0]["pattern_id"],run(f)[1][0]["pattern_id"])
        self.assertTrue(a.chart_pattern_quality.dropna().between(0,1).all())
        self.assertTrue(a.double_top[:20].isna().all())

    def test_no_wick_break(self):
        f = sample().iloc[:38].copy()
        f.loc[37,"low"] = 90
        self.assertEqual(run(f)[0].double_top.sum(),0)

    def test_invalidated(self):
        f = sample()
        f.loc[36,["high","close"]] = 110
        self.assertEqual(run(f)[1][-1]["status"],"invalidated")

    def test_expiry(self):
        self.assertEqual(run(sample(),ChartConfig(max_pattern_bars=21))[1][-1]["status"],"expired")

    def test_boundaries(self):
        for mode in ("missing","timestamp","zero","flat"):
            f = sample()
            if mode=="missing":
                f = f.drop(36)
            elif mode=="timestamp":
                f.loc[36,"open_time"] += 1
            elif mode=="zero":
                f.loc[36,"volume"] = 0
            else:
                f.loc[36,["high","low"]] = 100
            self.assertEqual(run(f)[0].double_top.sum(),0)
        f = sample()
        f["high"] = f["low"] = f.close
        self.assertTrue(run(f)[0].isna().all().all())

    def test_prefix_chunk_incremental(self):
        f = sample()
        a,e = run(f)
        for split in (1,33,36,38,39):
            b = f.copy()
            b.loc[split:,"volume"] *= 3
            pd.testing.assert_frame_equal(a[:split],run(b)[0][:split])
            pd.testing.assert_frame_equal(a[:split],run(f[:split])[0])
        for n in (1,13,35):
            stream = ChartStream("BTCUSDT","15m")
            parts = [stream.update(f[i:i+n]) for i in range(0,len(f),n)]
            pd.testing.assert_frame_equal(a,pd.concat([x for x,_ in parts]))
            self.assertEqual(e,sum([y for _,y in parts],[]))

    def test_overlap(self):
        stream = ChartStream("BTCUSDT","15m")
        f = sample()
        stream.update(f[:38])
        c = next(iter(stream.active.values()))
        stream.active["other"] = dict(c,pattern_id="other",pattern_name="triple_top")
        stream.active["same"] = dict(c,pattern_id="same")
        a,e = stream.update(f[38:])
        self.assertEqual(a.chart_pattern_count.sum(),2)
        self.assertEqual(sum(x["status"]=="suppressed" for x in e),1)

    def test_storage(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            f = sample()
            f = f.reindex(columns=list(f)+[str(i) for i in range(196-len(f.columns))],fill_value=0)
            src = root/"input.parquet"
            f.to_parquet(src,index=False)
            paths = [root/str(i) for i in range(4)]
            with patch("collectors.chart_features.source",return_value=src),patch(
                    "collectors.verify_chart.source",return_value=src):
                generate("BTCUSDT","15m",paths,1900000000000)
                verify_one("BTCUSDT","15m",paths,1900000000000)
            self.assertEqual(len(pq.read_schema(paths[1])),226)
            from collectors.resume_chart import reusable
            from collectors.resume_mtf import digest
            entry = dict(signature="ok",hashes=[digest(p) for p in paths])
            self.assertTrue(reusable(entry,"ok",paths))
            self.assertFalse(reusable(entry,"changed",paths))
            paths[0].write_bytes(b"bad")
            self.assertFalse(reusable(entry,"ok",paths))
            with self.assertRaises(OSError):
                commit([(paths[0],src,src.stat()),(root/"absent",root/"new",None)])
            self.assertEqual(len(pq.read_schema(src)),196)


def example(k,positive):
    def test(self):
        p = fixture(k)
        if not positive:
            p = [(x,100,s,c,v) for x,y,s,c,v in p]
        names = [item[0] for item in geometry(p,1.,CFG)]
        self.assertEqual(PATTERNS[k] in names,positive)
    return test


for k,name in enumerate(PATTERNS):
    for positive in (True,False):
        setattr(Shapes,"test_"+name+str(positive),example(k,positive))



class Breakouts(unittest.TestCase):
    def test_all_breakout_sides_and_unbroken_boundaries(self):
        for k,name in enumerate(PATTERNS):
            with self.subTest(name=name):
                points = fixture(k)
                shape = next(a for a in geometry(points,1.,CFG) if a[0]==name)
                _,_,d,upper,lower,_,_ = shape
                x = points[-1][0]+3
                high = upper[0]*x+upper[1]
                low = lower[0]*x+lower[1]
                self.assertGreater(high,low)
                stream = ChartStream("BTCUSDT","15m")
                stream.events = []
                stream.points = points
                stream.atr = 1.
                stream.bars.extend([((high+low)/2,10,high,low)]*20)
                stream.form(x,(x+1)*stream.step-1)
                self.assertIn(name,[c["pattern_name"] for c in stream.active.values()])
                self.assertFalse([e for e in stream.evaluate(x+1,(x+2)*stream.step-1,
                    (high+upper[0]+low+lower[0])/2,30) if e["pattern_name"]==name])
                close = high+2*upper[0]+2 if d>=0 else low+2*lower[0]-2
                confirmed = stream.evaluate(x+2,(x+3)*stream.step-1,close,30)
                self.assertIn(name,[e["pattern_name"] for e in confirmed])

    def test_feed_isolation(self):
        for field,value in (("market","usdm"),("symbol","XRPUSDT"),("timeframe","4h")):
            with self.assertRaises(ValueError):
                run(sample().assign(**{field:value}))


