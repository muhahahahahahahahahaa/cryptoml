import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from analysis.advanced_volume import (VolumeStream,VolumeConfig,COLUMNS,allocate,levels,minute_index)
from analysis.data_quality import Pipeline
from collectors.volume_features import build
from collectors.verify_volume import replay
from collectors.resume_volume import reusable,commit,digest

T = 1704067200000
CFG = VolumeConfig(profile_window_minutes=30,profile_bins=8)
S = "BTCUSDT"


def feed(n=130,missing=False):
    t = T+np.arange(n)*900000
    v = np.arange(n)%5+1.
    v[60] = 100.
    f = pd.DataFrame(dict(open_time=t,close_time=t+899999,open=100.,high=101.,low=99.,
        close=100.,volume=v,taker_buy_volume=v*.8,quote_asset_volume=100*v,number_of_trades=4))
    if missing:
        f = f.drop(63).reset_index(drop=True)
    x,q = Pipeline(S,"15m",1900000000000).update(f)
    times = T+np.arange(n*15)*60000
    m = pd.DataFrame(dict(open_time=times,close_time=times+59999,low=99.,high=101.,volume=1.))
    flags = m[["open_time","close_time"]].assign(segment=1,valid=True,incomplete=False)
    return x,q,minute_index(m,flags)


def run(f,q,m,cfg=CFG):
    return VolumeStream(S,"15m",cfg).update(f,q,m)[0]


class Profile(unittest.TestCase):
    def test_poc_value_area(self):
        a = levels(np.array([1.,4.,4.,1.]),10.,1.,12.,.7)
        self.assertEqual(tuple(a[:3]),(11.5,13,11))

    def test_nodes(self):
        a = levels(np.array([1.,8.,1.,9.,2.,7.,1.]),0.,1.,3.5,.7)
        self.assertEqual(tuple(a[3:7]),(5.5,1.5,4.5,2.5))

    def test_allocation(self):
        h,_,_,total = allocate(np.array([0.,1.,2.,4.]),np.array([4.,1.,3.,4.]),np.array([4.,2.,0.,5.]),4)
        np.testing.assert_allclose(h,[1,3,1,6])
        self.assertEqual(h.sum(),total)

    def test_random_conservation(self):
        rng = np.random.default_rng(12)
        a = rng.random(1440)
        h,_,_,total = allocate(a,a+rng.random(1440),rng.random(1440),64)
        self.assertAlmostEqual(total,h.sum(),places=8)

    def test_constant(self):
        h,b,w,_ = allocate(np.ones(20),np.ones(20),np.ones(20),8)
        self.assertEqual(tuple(levels(h,b,w,1.,.7)[:3]),(1,1,1))
        self.assertTrue(np.isnan(levels(h*0,b,w,1.,.7)).all())

    def test_gap(self):
        f,q,m = feed()
        m[4,29:] = 2
        a = run(f,q,m)
        self.assertTrue(np.isnan(a.vp_poc[1]))
        self.assertTrue(np.isfinite(a.vp_poc[3]))

    def test_incomplete(self):
        f,q,m = feed()
        q.loc[44,"incomplete"] = True
        self.assertTrue(run(f,q,m).iloc[44].isna().all())

    def test_configuration(self):
        with self.assertRaises(ValueError):
            VolumeConfig(research_version="v1")
        with self.assertRaises(ValueError):
            VolumeConfig(profile_bins=0)


class Dynamics(unittest.TestCase):
    def setUp(self):
        self.f,self.q,self.m = feed()
        self.x = run(self.f,self.q,self.m)

    def test_taker(self):
        np.testing.assert_allclose(self.x.cumulative_sell_volume,(self.f.volume*.2).cumsum())
        np.testing.assert_allclose(self.x.cumulative_buy_volume,self.f.taker_buy_volume.cumsum())
        np.testing.assert_allclose(self.x.cvd,self.f.volume_delta.cumsum())
        self.assertTrue(self.x.delta_ratio.between(-1,1).all())

    def test_reset(self):
        f,q,m = feed(missing=True)
        a = run(f,q,m)
        self.assertAlmostEqual(a.cvd[63],f.volume_delta[63])
        self.assertTrue(np.isnan(a.cvd_change_5[63]))
        pd.testing.assert_frame_equal(a.iloc[63:],run(f.iloc[63:],q.iloc[63:],m))

    def test_slope(self):
        self.assertAlmostEqual(self.x.cvd_slope_20[40],np.polyfit(np.arange(20),self.x.cvd[21:41],1)[0])

    def test_distribution(self):
        v = self.f.volume[40:60]
        self.assertAlmostEqual(self.x.volume_zscore_20[60],(100-v.mean())/v.std(ddof=0))
        self.assertEqual(self.x.volume_spike[60],1)
        self.assertEqual(self.x.selling_absorption_proxy[60],1)
        self.assertAlmostEqual(self.x.volume_percentile[100],9.5)

    def test_zero(self):
        f,q,m = feed()
        f.loc[:,["volume","number_of_trades","taker_buy_volume","volume_delta","obv"]] = 0.
        f.loc[:,["high","low"]] = 100.
        x = run(f,q,m)
        self.assertTrue(x.volume_zscore_20.isna().all())
        self.assertTrue(x.average_trade_size.isna().all())
        self.assertTrue(x.cvd.eq(0).all())
        self.assertTrue(x.delta_ratio.isna().all())

    def test_divergences(self):
        for bull in (True,False):
            f,q,m = feed()
            if not bull:
                f.taker_buy_volume = .2*f.volume
                f.volume_delta = 2*f.taker_buy_volume-f.volume
                f.buy_pressure,f.sell_pressure = .2,.8
            k = "low" if bull else "high"
            for i,price in ((19,98 if bull else 102),(30,97 if bull else 103)):
                f.loc[i,k] = price
                f.loc[i+3,"swing_"+k] = 1
                f.loc[i+3,"last_swing_"+k] = price
            a = run(f,q,m)
            for measure in ("cvd","volume"):
                flag = a[("bullish_" if bull else "bearish_")+measure+"_divergence"]
                self.assertEqual(flag[33],1)
                self.assertEqual(flag.sum(),1)
                self.assertEqual(flag[30],0)

    def test_chunks(self):
        for size in (1,17,79):
            stream = VolumeStream(S,"15m",CFG)
            blocks = [stream.update(self.f[i:i+size],self.q[i:i+size],self.m[:,:15*(i+size)])[0]
                      for i in range(0,len(self.f),size)]
            pd.testing.assert_frame_equal(pd.concat(blocks),self.x,check_exact=True)

    def test_prefix(self):
        self.m[3,900:] *= 5
        pd.testing.assert_frame_equal(self.x[:60],run(self.f,self.q,self.m)[:60])
        pd.testing.assert_frame_equal(self.x[:60],run(self.f[:60],self.q[:60],self.m[:,:900]))

    def test_bad_values(self):
        for key in ("volume","volume_delta","taker_buy_volume"):
            with self.assertRaises(ValueError):
                run(self.f.assign(**{key:np.inf}),self.q,self.m)

    def test_storage(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src = root/"src.parquet"
            f = self.f.reindex(columns=list(self.f)+[str(i) for i in range(102)],fill_value=0)
            f.to_parquet(src,index=False)
            q = root/"q.parquet"
            self.q.to_parquet(q,index=False)
            files = [root/name for name in ["volume","research","export"]]
            with patch("collectors.volume_features.feature",return_value=src),patch(
                    "collectors.volume_features.audit",return_value=q),patch(
                    "collectors.volume_features.downstream",return_value=[src,src]):
                build(S,"15m",self.m,files,CFG)
                self.assertEqual(replay(S,"15m",self.m,files,CFG),len(f))
            self.assertEqual(len(pq.read_schema(files[1])),266)
            sig = {"rows":len(f)}
            entry = dict(signature=sig,hashes=[digest(p) for p in files],rows=len(f))
            self.assertTrue(reusable(entry,sig,files))
            self.assertFalse(reusable(entry,{"rows":0},files))
            with self.assertRaises(OSError):
                commit([(files[1],src,src.stat()),(root/"absent",q,q.stat())])
            self.assertEqual(len(pq.read_schema(src)),226)


