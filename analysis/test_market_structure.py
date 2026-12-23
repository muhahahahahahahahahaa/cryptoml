import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd

from analysis.market_structure import (COLUMNS, DTYPES, StructureConfig, StructureStream,
                                       market_structure)
from collectors.structure_features import Statistics, commit, stage

PATH = [9,12,7,14,9,12,16,17,8,6,7,5,8,4,3,10]
FAST = StructureConfig(1,1,2)


def candles(prices=PATH):
    x = np.asarray(prices, dtype=float)
    t = np.arange(len(x))*60000
    return pd.DataFrame(dict(open_time=t, close_time=t+59999, open=x, high=x+.2,
                             low=x-.2, close=x, volume=1.))


def calculate(prices=PATH):
    return market_structure(candles(prices), "1m", FAST)


class StructureTests(unittest.TestCase):
    def test_swing_high(self):
        f = calculate()
        self.assertEqual(f.swing_high[2],1)
        self.assertAlmostEqual(f.last_swing_high[2],12.2)
        self.assertTrue(pd.isna(f.higher_high[2]))

    def test_swing_low(self):
        f = calculate()
        self.assertEqual(f.swing_low[3],1)
        self.assertAlmostEqual(f.last_swing_low[3],6.8)
        self.assertTrue(pd.isna(f.lower_low[3]))

    def test_higher_high(self):
        self.assertEqual(calculate().higher_high[4],1)

    def test_higher_low(self):
        self.assertEqual(calculate().higher_low[5],1)

    def test_lower_high(self):
        self.assertEqual(calculate().lower_high[11],1)

    def test_lower_low(self):
        self.assertEqual(calculate().lower_low[10],1)

    def test_equal(self):
        f = calculate([9,12,7,12.01,7.01,10])
        self.assertEqual((f.equal_high[4], f.equal_low[5], f.market_trend[5]),(1,1,0))

    def test_bos(self):
        for x, name in ((PATH,"bullish_bos"),(30-np.array(PATH),"bearish_bos")):
            f = calculate(x)
            self.assertEqual(f[name][6],1)
            self.assertTrue(pd.isna(f.bars_since_bos[5]))
            self.assertEqual(f.bars_since_bos[7],1)

    def test_choch_prior_state_and_event_clock(self):
        for x, name in ((PATH,"bearish_choch"),(30-np.array(PATH),"bullish_choch")):
            f, log = StructureStream("1m",FAST).update(candles(x),events=True)
            self.assertEqual(f[name][8],1)
            self.assertEqual(f.bars_since_choch[8],0)
            self.assertEqual(f.bars_since_choch[9],1)
            self.assertEqual(f.bullish_bos[8]+f.bearish_bos[8],0)
            self.assertEqual(log.loc[log.event==name,"pivot_open_ms"].iloc[0],4*60000)

    def test_transition(self):
        f = calculate()
        self.assertEqual(f.market_trend.iloc[5:12].tolist(),[1,1,1,0,0,0,-1])
        self.assertTrue(f.trend_strength.dropna().between(0,1).all())
        self.assertEqual(f.trend_strength[8],0)
        self.assertEqual(str(f.market_trend.dtype),"Int8")

    def test_delay_and_ties(self):
        f, log = StructureStream("1m").update(candles([1,2,3,8,8,6,3,2,1]),events=True)
        self.assertTrue(f.last_swing_high.iloc[:7].isna().all())
        self.assertEqual(f.swing_high[7],1)
        self.assertEqual(log.pivot_open_ms[0],240000)
        self.assertEqual(log.confirmation_close_ms[0],479999)

    def test_no_future(self):
        frame = candles()
        changed = frame.copy()
        changed.loc[9:,"high"] = 999
        stream = lambda x: market_structure(x,"1m",FAST).iloc[:9]
        pd.testing.assert_frame_equal(stream(frame), stream(changed))

    def test_prefix(self):
        frame = candles()
        full = calculate()
        for n in range(1,len(frame)):
            pd.testing.assert_frame_equal(full.iloc[:n],market_structure(frame.iloc[:n],"1m",FAST))

    def test_gap_atr_reset(self):
        f = candles(PATH+PATH)
        f.loc[16:,["open_time","close_time"]] += 60000
        after = market_structure(f,"1m",FAST).iloc[16:].reset_index(drop=True)
        pd.testing.assert_frame_equal(after, calculate())

    def test_invalid_and_unclosed(self):
        f = candles()
        f.loc[8,"close_time"] += 1
        result = market_structure(f,"1m",FAST,as_of_ms=f.close_time.iloc[-1])
        self.assertTrue(result.iloc[[8,9,-1]].isna().all().all())
        self.assertTrue(result.bars_since_bos.iloc[8:].isna().all())
        f.loc[6,["open_time","close_time"]] = f.loc[5,["open_time","close_time"]]
        self.assertTrue(market_structure(f,"1m",FAST).iloc[6].isna().all())

    def test_flat_zero_volume_and_missing(self):
        f = candles()
        f.loc[8,["high","low"]] = 8.
        f.loc[9,"volume"] = 0
        f.loc[10,"low"] = np.nan
        self.assertTrue(market_structure(f,"1m",FAST).iloc[8:11].isna().all().all())

    def test_no_repeat(self):
        f = calculate(PATH[:7]+[17,18,19,20,21])
        self.assertEqual(f.bullish_bos.sum(),1)
        self.assertEqual(f.bars_since_bos.iloc[-1],5)

    def test_chunks(self):
        frame = candles(PATH*6)
        frame.loc[20,"volume"] = 0
        frame.loc[30:,["open_time","close_time"]] += 60000
        for size in (3,8,29):
            stream = StructureStream("1m")
            pieces = [stream.update(frame.iloc[i:i+size]) for i in range(0,len(frame),size)]
            pd.testing.assert_frame_equal(pd.concat(pieces),market_structure(frame,"1m"),check_exact=True)

    def test_incremental(self):
        stream = StructureStream("1m", FAST)
        f = candles()
        pd.testing.assert_frame_equal(pd.concat([stream.update(f.iloc[i:i+1]) for i in range(len(f))]),
                                      calculate(),check_exact=True)

    def test_calendar(self):
        for code, freq in [("1w","W-MON"),("1M","MS")]:
            f = candles()
            t = pd.date_range("2024-01-01",periods=len(f)+1,freq=freq,tz="UTC").as_unit("ms").asi8
            f["open_time"],f["close_time"] = t[:-1],t[1:]-1
            pd.testing.assert_frame_equal(market_structure(f,code,FAST),calculate())
            f[["open_time","close_time"]] += 86400000
            self.assertTrue(market_structure(f,code,FAST).isna().all().all())

    def test_constant(self):
        f = calculate([10]*60)
        self.assertEqual(f.swing_high.sum()+f.swing_low.sum(),0)
        self.assertTrue(f.market_trend.isna().all())

    def test_insufficient(self):
        self.assertTrue(calculate([1,2]).isna().all().all())

    def test_config_and_price_distance(self):
        with self.assertRaises(ValueError):
            StructureConfig(right_bars=0)
        f = candles()
        f.loc[6,"close"] = f.loc[6,"open"] = 13
        f.loc[6,"low"] = 12
        self.assertEqual(market_structure(f,"1m",FAST).bullish_bos[6],0)
        wick = StructureConfig(1,1,2,breakout_confirmation="wick")
        self.assertEqual(market_structure(f,"1m",wick).bullish_bos[6],1)
        self.assertAlmostEqual(calculate().distance_swing_high[6],100*(16/14.2-1))


class StorageTests(unittest.TestCase):
    def test_preserve_and_csv_parquet_consistency(self):
        from analysis.candlestick import PATTERNS
        base = candles(PATH*4)
        for i in range(49-len(base.columns)):
            base[f"base_{i}"] = i
        for col in PATTERNS:
            base[col] = pd.array([1]*len(base), dtype="Int8")
        with TemporaryDirectory() as folder:
            csv, pq = Path(folder)/"a.csv", Path(folder)/"a.parquet"
            base.to_csv(csv,index=False)
            base.to_parquet(pq,index=False)
            a,b = [stage(p,p,Statistics("BTCUSDT","1m"),10**13) for p in (csv,pq)]
            out = pd.read_parquet(b)
            pd.testing.assert_frame_equal(out.iloc[:,:74],base,check_exact=True)
            self.assertEqual(out.shape[1],124)
            pd.testing.assert_frame_equal(pd.read_csv(a,dtype=DTYPES)[list(COLUMNS)],out[list(COLUMNS)])

    def test_atomic_failure(self):
        with TemporaryDirectory() as folder:
            pending = []
            for i in range(2):
                old, new = Path(folder)/str(i), Path(folder)/f"tmp{i}"
                old.write_bytes(b"original")
                new.write_bytes(b"replacement")
                pending.append((new,old,old.stat()))
            original = Path.replace
            def fail(path, dest):
                if path.name=="tmp1":
                    raise OSError("simulated failure")
                return original(path,dest)
            with patch.object(Path,"replace",fail), self.assertRaises(OSError):
                commit(pending)
            for _,path,_ in pending:
                self.assertEqual(path.read_bytes(), b"original")

