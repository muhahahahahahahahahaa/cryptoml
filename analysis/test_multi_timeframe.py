import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from analysis.multi_timeframe import (ADDED, FEATURES, FRAMES, HIGHER, STEPS, Feed, MTFConfig,
                                      MTFStream, align, milliseconds)
from collectors.mtf_features import Metrics, generate, zero_ranges
from collectors.resume_mtf import cached, commit, digest
from collectors.verify_mtf import verify_symbol

DAY = 1704067200000
MIN = 60000
SYMBOL = "BTCUSDT"
T = DAY+615*MIN


def candles(tf, minutes, trend=1):
    t = DAY+np.array(minutes,dtype="int64")*MIN
    f = pd.DataFrame(dict(open_time=t-STEPS[tf],close_time=t-1,open=100.,high=102.,
                          low=98.,close=100.,volume=5.,atr_14=2.,number_of_trades=3))
    for col in FEATURES:
        f[col] = 0.
    f["market_trend"] = trend
    f["rsi_14"], f["adx_14"], f["volume_ratio"] = 40.,30.,1.2
    f["support_1"], f["resistance_1"] = 99.,101.
    f["support_zone_width"],f["resistance_zone_width"] = 1.,1.
    return f


def feed(tf="15m",minutes=(615,),trend=1):
    return Feed(SYMBOL,tf,candles(tf,minutes,trend))


def context():
    return {"30m":feed("30m",[570,600,630,660]),"1h":feed("1h",[540,600,660]),
            "4h":feed("4h",[240,480,720])}


class Alignment(unittest.TestCase):
    def setUp(self):
        self.s = context()
        self.b = feed()

    def test_30m(self):
        self.assertEqual(align(self.b,self.s)[1].tf30m_end_ms[0],T-15*MIN)

    def test_hour(self):
        self.assertEqual(align(self.b,self.s)[1].tf1h_end_ms[0],T-15*MIN)

    def test_4h(self):
        self.assertEqual(align(self.b,self.s)[1].tf4h_end_ms[0],T-135*MIN)

    def test_exact_boundary(self):
        _,a = align(feed(minutes=[600]),self.s)
        self.assertEqual(a.tf1h_available_ms[0],a.decision_ms[0])

    def test_inclusive(self):
        self.assertEqual(align(self.b,self.s)[1].decision_ms[0],self.b.frame.close_time[0]+1)

    def test_latency(self):
        cfg = MTFConfig(latency_ms=(0,1,1,0))
        out,a = align(feed(minutes=[600,615]),self.s,cfg)
        self.assertTrue(pd.isna(a.tf1h_end_ms[0]))
        self.assertEqual(a.tf1h_available_ms[1],DAY+600*MIN+1)
        self.assertEqual(out.mtf_valid_count.tolist(),[2,4])

    def test_receipt(self):
        f = self.s["1h"].frame
        f["available_time"]=f.close_time+1
        f.loc[1,"available_time"]=T+1
        self.assertTrue(pd.isna(align(self.b,self.s)[0].tf1h_rsi_14[0]))

    def test_missing(self):
        self.s["1h"] = feed("1h",[540,660])
        self.assertTrue(align(self.b,self.s)[0].filter(regex="^tf1h").isna().all().all())

    def test_invalid(self):
        for col in ("open_time","close_time","volume","high"):
            sources=context()
            sources["30m"].frame.loc[1,col]=0
            self.assertTrue(pd.isna(align(self.b,sources)[1].tf30m_end_ms[0]))

    def test_stale(self):
        self.s["4h"]=feed("4h",[240])
        self.assertTrue(pd.isna(align(self.b,self.s)[0].tf4h_market_trend[0]))

    def test_no_future(self):
        out,a=align(self.b,{"1h":feed("1h",[660])})
        self.assertTrue(pd.isna(a.tf1h_available_ms[0]))
        self.assertEqual(out.mtf_valid_count[0],1)

    def test_prefix(self):
        b=feed(minutes=[585,600,615,630,645,660])
        p=feed(minutes=[585,600,615])
        sources={k:Feed(SYMBOL,k,v.frame[v.frame.close_time<T]) for k,v in self.s.items()}
        pd.testing.assert_frame_equal(align(p,sources)[0],align(b,self.s)[0].iloc[:3])

    def test_future_mutation(self):
        before=align(self.b,self.s)[0]
        for v in self.s.values():
            v.frame.loc[v.frame.close_time>T,"rsi_14"]=999.
        pd.testing.assert_frame_equal(before,align(self.b,self.s)[0])

    def test_missing_base(self):
        out,a=align(feed(minutes=[585,615,630]),self.s)
        self.assertEqual(len(out),3)
        self.assertTrue(pd.isna(a.tf1h_end_ms[1]))
        self.assertEqual(a.tf30m_end_ms[2],DAY+630*MIN)

    def test_invalid_base(self):
        self.b.frame["volume"]=0.
        self.assertTrue(align(self.b,self.s)[0][list(ADDED)].isna().all().all())

    def test_unclosed(self):
        self.assertFalse(align(self.b,self.s,as_of_ms=T-1)[1].base_valid[0])

    def test_symbol(self):
        self.s["4h"]=Feed("ETHUSDT","4h",self.s["4h"].frame)
        with self.assertRaises(ValueError):
            align(self.b,self.s)

    def test_market(self):
        b=Feed(SYMBOL,"15m",self.b.frame,"usdm")
        with self.assertRaises(ValueError):
            align(b,self.s)
        sources={k:Feed(SYMBOL,k,v.frame,"usdm") for k,v in self.s.items()}
        self.assertEqual(align(b,sources)[1].market[0],"usdm")

    def test_weight_bounds(self):
        self.assertEqual(align(self.b,self.s)[0].mtf_trend_score[0],1)
        self.s["1h"].frame["market_trend"]=-1
        cfg=MTFConfig(weights=(0,0,1,0))
        self.assertEqual(align(self.b,self.s,cfg)[0].mtf_trend_score[0],-1)
        with self.assertRaises(ValueError):
            MTFConfig(weights=(0,0,0,0))

    def test_conflict(self):
        self.s["30m"].frame["market_trend"]=-1
        out,_=align(self.b,self.s)
        self.assertEqual(out.mtf_trend_conflict[0],1)
        self.assertAlmostEqual(out.mtf_trend_score[0],.5)

    def test_count(self):
        self.s["1h"].frame["market_trend"]=np.nan
        self.s["4h"].frame["market_trend"]=0
        out,_=align(self.b,self.s)
        self.assertEqual(out.mtf_valid_count[0],3)
        self.assertAlmostEqual(out.mtf_trend_score[0],.45/.65)

    def test_warmup(self):
        for v in self.s.values():
            v.frame["adx_14"]=np.nan
        self.b.frame["adx_14"]=np.nan
        out,_=align(self.b,self.s)
        self.assertTrue(pd.isna(out.mtf_adx_mean[0]))
        self.assertEqual(out.mtf_rsi_mean[0],40)

    def test_support(self):
        self.s["1h"].frame["distance_support_1"]=25
        out,_=align(self.b,self.s)
        self.assertEqual(out.mtf_support_confluence[0],1)
        self.assertEqual(out.tf1h_distance_support_1[0],25)
        self.b.frame["close"]=101.
        self.assertEqual(align(self.b,self.s)[0].mtf_support_confluence[0],0)

    def test_resistance(self):
        self.assertEqual(align(self.b,self.s)[0].mtf_resistance_confluence[0],1)
        for v in self.s.values():
            v.frame["resistance_1"]=110.
        self.assertEqual(align(self.b,self.s)[0].mtf_resistance_confluence[0],0)

    def test_deduplicate(self):
        self.s["1h"].frame["bullish_bos"]=1
        out,a=align(feed(minutes=[600,615,630,645]),self.s)
        self.assertEqual(out.tf1h_bullish_bos.sum(),4)
        m=Metrics(SYMBOL)
        m.add(out,a)
        self.assertEqual(m.finish()["1h_unique_bullish_bos"],1)

    def test_chunked(self):
        b=feed(minutes=[585,600,615,630,645,660])
        for size in (1,2,4):
            stream=MTFStream(SYMBOL,self.s)
            blocks=[stream.update(Feed(SYMBOL,"15m",b.frame.iloc[i:i+size])) for i in range(0,6,size)]
            for k,expected in enumerate(align(b,self.s)):
                pd.testing.assert_frame_equal(pd.concat([v[k] for v in blocks]),expected,check_exact=True)

    def test_incremental(self):
        s=MTFStream(SYMBOL,{"1h":feed("1h",[540])})
        s.update(feed(minutes=[585,600]))
        s.set_sources(self.s)
        out,_=s.update(self.b)
        pd.testing.assert_frame_equal(out,align(self.b,self.s)[0])

    def test_absent(self):
        f,_=align(self.b,{})
        self.assertTrue(f[list(ADDED[:60])].isna().all().all())
        self.assertEqual(f.mtf_valid_count[0],1)
        self.assertTrue(pd.isna(f.mtf_trend_alignment[0]))

    def test_units(self):
        self.assertEqual(milliseconds(pd.Series([T,T*1000,T*10**6,T//1000])).tolist(),[T]*4)
        end=pd.Series([T-1,T*1000-1,T*10**6-1,T//1000-1])
        self.assertEqual(milliseconds(end,inclusive=True).tolist(),[T-1]*4)
        self.assertEqual(milliseconds(pd.Series([pd.Timestamp(T,unit="ms",tz="UTC")]))[0],T)


class Storage(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_checkpoint(self):
        path=self.root/"a.mtf.tmp"
        path.write_bytes(b"good")
        entry=dict(names=[path.name],signature=1,digests=[digest(path)])
        self.assertEqual(cached(entry,1,[path]),[path])
        self.assertIsNone(cached(entry,2,[path]))
        path.write_bytes(b"bad")
        self.assertIsNone(cached(entry,1,[path]))

    def test_rollback(self):
        pairs=[]
        for i in range(2):
            p=self.root/f"old{i}"
            t=self.root/f"tmp{i}"
            p.write_bytes(b"A")
            t.write_bytes(b"B")
            pairs.append((t,p,p.stat()))
        pairs[1][0].unlink()
        with self.assertRaises(OSError):
            commit(pairs)
        self.assertTrue(all(p.read_bytes()==b"A" for t,p,_ in pairs))

    def test_original_and_csv_parquet(self):
        base=candles("15m",[585,600,615,630])
        from analysis.candlestick import PATTERNS
        from analysis.market_structure import COLUMNS as STRUCT
        from analysis.support_resistance import COLUMNS as SR
        names=list(base.columns)
        existing=list(PATTERNS+STRUCT+SR)
        fields=[k for k in names if k not in existing]
        fields += [f"x{i}" for i in range(49-len(fields))]
        base=base.reindex(columns=fields+existing,fill_value=0)
        src=self.root/"input.parquet"
        base.to_parquet(src,index=False)
        paths=[self.root/p for p in ("a.parquet","a.csv","log.parquet")]
        with patch("collectors.mtf_features.source_path",return_value=src),patch(
            "collectors.mtf_features.load_context",return_value=context()),patch(
            "collectors.verify_mtf.source_path",return_value=src),patch(
            "collectors.verify_mtf.load_context",return_value=context()):
            generate(SYMBOL,paths,T+3600000)
            verify_symbol(SYMBOL,paths,T+3600000)
        saved=pd.read_parquet(paths[0])
        self.assertEqual(saved.shape,(4,196))
        pd.testing.assert_frame_equal(saved.iloc[:,:124],base,check_exact=True)


    def test_flat_windows(self):
        frame = candles("15m",range(15,301,15))
        frame.loc[7,["high","low"]] = 100.
        path = self.root/"sample.parquet"
        frame.to_parquet(path,index=False)
        with patch("collectors.mtf_features.source_path",return_value=path), patch(
                "collectors.mtf_features.CANDLE_LIMITS",["15m"]):
            row = zero_ranges(SYMBOL,T).iloc[0]
        self.assertEqual(row.zero_range_positive_volume,1)
        self.assertEqual(row.zero_range_positive_trades,1)
        self.assertEqual(row.lost_valid_7_bar_windows_positive_volume,6)
