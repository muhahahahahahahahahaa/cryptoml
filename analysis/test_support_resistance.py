import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from analysis.support_resistance import (COLUMNS, DTYPES, SRStream, SRConfig, support_resistance,
                                         ID, COUNT, PIVOTS, ROLE, WIDTH, CENTER)
from analysis.candlestick import PATTERNS
from analysis.market_structure import COLUMNS as STRUCTURE
from collectors.sr_features import Metrics, stage
from collectors.structure_features import commit

CFG = SRConfig(atr_period=1, minimum_touches=1, breakout_buffer_atr=0,
               zone_half_width_atr=.25, touch_cooldown_bars=2)


def bars(prices, lows=None, highs=None):
    x = np.array(prices,float)
    t = np.arange(len(x))*60000
    df = pd.DataFrame(dict(open_time=t,close_time=t+59999,open=x,close=x,
                           high=x+1,low=x-1,volume=1.))
    for side,data in (("low",lows),("high",highs)):
        df["swing_"+side] = 0
        df["last_swing_"+side] = np.nan
        for i,level in (data or {}).items():
            df.loc[i,"swing_"+side] = 1
            df.loc[i,"last_swing_"+side] = level
    return df


def stream(config=CFG):
    return SRStream("BTCUSDT","1m",config)


def run(frame,**kwargs):
    return stream(replace(CFG,**kwargs)).update(frame)


def sequence():
    return bars([98,98,102,101,103,98,97,96,102,100,104,105],
                {0:95,3:96,6:95,9:97},{0:100,5:104,9:103})


class ZoneTests(unittest.TestCase):
    def test_support(self):
        self.assertEqual(run(bars([101],{0:100})).support_1[0],100)

    def test_resistance(self):
        self.assertEqual(run(bars([99],highs={0:100})).resistance_1[0],100)

    def test_atr(self):
        f=bars([105],{0:100})
        f.loc[0,"high"]=108
        self.assertEqual(run(f).support_zone_width[0],2)

    def test_cluster(self):
        f=bars([110,110],{0:100,1:101})
        result=run(f)
        self.assertEqual(result.support_1[1],100.5)
        self.assertTrue(pd.isna(result.support_2[1]))

    def test_merge_identity(self):
        s=stream()
        _,log=s.update(bars([110,110],{0:100,1:100.5}),events=True)
        self.assertEqual(log.zone_id.tolist(),[1,1])
        self.assertEqual(s.zones[0,PIVOTS],2)

    def test_bounds(self):
        f=run(sequence())
        for col in COLUMNS[6:12]:
            self.assertTrue(f[col].dropna().between(0,1).all())

    def test_independent(self):
        f=run(bars([103,103,100,100,100,103,100],{0:100}),minimum_touches=2)
        self.assertTrue(pd.isna(f.support_1[1]))
        self.assertEqual(f.support_touches.iloc[2:].tolist(),[2,2,2,2,3])

    def test_cooldown(self):
        f=run(bars([103,100,103,100],{0:100}),touch_cooldown_bars=5)
        self.assertEqual(f.support_touches.iloc[-1],1)

    def test_order(self):
        f=run(bars([110]*4,{0:95,1:101,2:97,3:105}))
        self.assertEqual(f.iloc[-1,:3].tolist(),[105,101,97])
        self.assertAlmostEqual(f.distance_support_1.iloc[-1],500/110)

    def test_breakout_prior_state(self):
        f=run(bars([99,102,103],highs={0:100,1:102}))
        self.assertEqual(f.resistance_breakout.tolist(),[0,1,0])

    def test_breakdown(self):
        self.assertEqual(run(bars([101,98],{0:100})).support_breakdown.tolist(),[0,1])

    def test_false_breakout_delay(self):
        f=run(bars([99,102,102,98],highs={0:100}))
        self.assertEqual(f.false_breakout.tolist(),[0,0,0,1])
        self.assertEqual(f.support_breakdown.sum(),0)

    def test_false_breakdown_delay(self):
        f=run(bars([101,98,98,102],{0:100}))
        self.assertEqual(f.false_breakdown.tolist(),[0,0,0,1])

    def test_retests(self):
        f=run(bars([99,102,101,101],highs={0:100}))
        self.assertEqual(f.support_retest.tolist(),[0,0,1,0])
        g=run(bars([101,98,99,99],{0:100}))
        self.assertEqual(g.resistance_retest.tolist(),[0,0,1,0])

    def test_role_reversal(self):
        f=run(bars([99,102,98],highs={0:100}))
        self.assertEqual(f.support_1[1],100)
        self.assertEqual(f.resistance_1[2],100)

    def test_overlap(self):
        f=run(bars([100,100],{0:99.75,1:100.25}),merge_distance_atr=.05)
        self.assertEqual(f.iloc[-1,:2].tolist(),[99.75,100.25])
        self.assertEqual(f.near_support[1],1)

    def test_expiration_and_capacity(self):
        f=run(bars([110]*4,{0:95}),expire_bars=2)
        self.assertTrue(pd.isna(f.support_1[3]))
        f=run(bars([110]*3,{0:95,1:99,2:104}),max_active_zones=2)
        self.assertTrue(pd.isna(f.support_3[2]))

    def test_gap_reset(self):
        f=sequence()
        f.loc[2:,["open_time","close_time"]]+=60000
        out=run(f)
        self.assertEqual(out.resistance_breakout[2],0)
        self.assertTrue(pd.isna(out.support_1[2]))
        self.assertTrue(run(f,atr_period=2).iloc[2].isna().all())

    def test_timestamp(self):
        f=sequence()
        f.loc[1,"close_time"]+=1
        self.assertTrue(run(f).iloc[1].isna().all())
        self.assertTrue(SRStream("BTC","1m",CFG,as_of_ms=59999).update(f).isna().all().all())

    def test_constant(self):
        f=bars([100]*20)
        f["high"]=f["low"]=100
        self.assertTrue(run(f).isna().all().all())

    def test_zero_volume(self):
        f=sequence()
        f.loc[0,"volume"]=0
        self.assertTrue(run(f).iloc[0].isna().all())

    def test_warmup(self):
        self.assertTrue(support_resistance(sequence(),"1m").isna().all().all())

    def test_no_future(self):
        f=sequence()
        old=run(f)
        f.loc[7:,"high"]=1000
        pd.testing.assert_frame_equal(old.iloc[:7],run(f).iloc[:7])

    def test_prefix(self):
        f=sequence()
        for i in range(1,len(f)):
            pd.testing.assert_frame_equal(run(f).iloc[:i],run(f.iloc[:i]))

    def test_chunks(self):
        f=sequence()
        for size in (2,5,7):
            s=stream()
            parts=[s.update(f.iloc[i:i+size]) for i in range(0,len(f),size)]
            pd.testing.assert_frame_equal(run(f),pd.concat(parts),check_exact=True)

    def test_incremental(self):
        f=sequence()
        s=stream()
        parts=[s.update(f.iloc[[i]]) for i in range(len(f))]
        pd.testing.assert_frame_equal(run(f),pd.concat(parts),check_exact=True)

    def test_checkpoint(self):
        s=stream()
        f=sequence()
        s.update(f.iloc[:3])
        snap=json.loads(json.dumps(s.snapshot()))
        t=stream().restore(snap,expected_timestamp=179999)
        pd.testing.assert_frame_equal(t.update(f.iloc[3:]),run(f).iloc[3:],check_exact=True)
        for bad in (dict(symbol="ETHUSDT"),dict(market="futures"),dict(timeframe="5m"),
                    dict(config_hash="other"),dict(schema_version=-1),dict(last_timestamp=0)):
            with self.assertRaises(ValueError):
                stream().restore({**snap,**bad},expected_timestamp=179999)

    def test_calendar_and_futures(self):
        for code, freq in (("1w","W-MON"),("1M","MS")):
            f=sequence()
            t=pd.date_range("2024-01-01",periods=len(f)+1,freq=freq,tz="UTC").as_unit("ms").asi8
            f.open_time,f.close_time=t[:-1],t[1:]-1
            out=SRStream("BTCUSDT",code,{code:CFG},market="futures").update(f)
            pd.testing.assert_frame_equal(out,run(sequence()))

    def test_late_break(self):
        f=run(bars([99,102,103,98],highs={0:100}),false_breakout_window=1)
        self.assertEqual(f.false_breakout.sum(),0)
        self.assertEqual(f.support_breakdown.sum(),1)


class Files(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root=Path(folder.name)
        f=sequence()
        self.base=f.iloc[:,:7].copy()
        for i in range(42):
            self.base[f"field{i}"]=i
        for k in (*PATTERNS,*STRUCTURE):
            self.base[k]=f[k] if k in f else 0
        self.csv=self.root/"1m.csv"
        self.pq=self.root/"1m.parquet"
        self.base.to_csv(self.csv,index=False)
        self.base.to_parquet(self.pq,index=False)

    def test_preservation(self):
        out=stage(self.pq,self.pq,Metrics("BTCUSDT","1m"),10**13)
        pd.testing.assert_frame_equal(pd.read_parquet(out).iloc[:,:94],self.base,check_exact=True)

    def test_csv_parquet(self):
        with patch("collectors.sr_features.CONFIGS",{"1m":CFG}):
            a,b=[stage(p,p,Metrics("BTCUSDT","1m"),10**13) for p in (self.csv,self.pq)]
        pd.testing.assert_frame_equal(pd.read_csv(a,dtype=DTYPES),pd.read_parquet(b))

    def test_rollback(self):
        paths=[self.csv,self.pq]
        contents=[p.read_bytes() for p in paths]
        pending=[(stage(p,p,Metrics("BTCUSDT","1m"),10**13),p,p.stat()) for p in paths]
        original=Path.replace
        def fail(path,dest):
            if path==pending[1][0]:
                raise OSError("Simulated failure")
            return original(path,dest)
        with patch.object(Path,"replace",fail),self.assertRaises(OSError):
            commit(pending)
        self.assertEqual(contents,[p.read_bytes() for p in paths])


    def test_stale_batch_checkpoint(self):
        from collectors.resume_sr import checkpoint
        from collectors.sr_features import AUDIT
        from collectors.resume_sr import digest
        sources=[self.csv,self.pq]
        key=("BTCUSDT","1m")
        signature,_=checkpoint(key,sources,{})
        files=[self.root/f"{n}.sr.tmp" for n in range(3)]
        for f in files:
            f.write_bytes(b"verified")
        record=dict(signature=signature,files=[f.name for f in files],sha=[digest(f) for f in files])
        with patch("collectors.resume_sr.AUDIT",self.root/AUDIT.name):
            self.assertEqual(checkpoint(key,sources,record)[1],files)
            files[1].write_bytes(b"corrupt")
            self.assertIsNone(checkpoint(key,sources,record)[1])
            self.assertIsNone(checkpoint(("ETHUSDT","1m"),sources,record)[1])
