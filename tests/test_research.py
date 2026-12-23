import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pandas as pd
import numpy as np
from strategies.config import Experiment
from strategies.entry_candidates import allowed,candidates,matrix,ids
from risk.trade_costs import costs,settlements
from risk.validation import barriers
from labeling.generate_labels import simulate
from labeling.verify_labels import verify,reusable
from labeling.resume_labels import commit,pending,digest

C = Experiment(bars=1,stop_factor=1,target_factor=2)

def frame(n=1):
    f = pd.DataFrame(0.,index=range(n),columns=allowed("futures"))
    f["close_time"] = (np.arange(n)+1)*900000-1
    f["atr_14"],f["close"] = 1.,100.
    f["ema_20"],f["ema_50"],f["tf1h_market_trend"],f["adx_14"] = 99,95,1,30
    return f

def run(d=1,high=100,low=100,opening=100,gap=None,missing=None,n=17,c=C):
    t = np.arange(14,14+n)*60000
    x = np.full((n,4),100.)
    x[2] = [opening,max(opening,high),min(opening,low),100]
    if gap:
        x[3] = gap
    if missing:
        t,x = np.delete(t,missing),np.delete(x,missing,axis=0)
    r = simulate(frame(),(t,x,np.ones(len(t))),None,"futures","BTC",d,c)
    verify(r,d,c)
    return r.iloc[0]

class Research(unittest.TestCase):
    def test_long_tp(self): self.assertEqual(run(high=102).label,1)
    def test_long_sl(self): self.assertEqual(run(low=99).label,-1)
    def test_short_tp(self): self.assertEqual(run(-1,low=98).label,1)
    def test_short_sl(self): self.assertEqual(run(-1,high=101).label,-1)
    def test_timeout(self): self.assertEqual(run().label,0)
    def test_ambiguous(self): self.assertTrue(pd.isna(run(high=103,low=98).label))
    def test_missing(self): self.assertEqual(run(missing=4).exit_reason,"incomplete")
    def test_end(self): self.assertEqual(run(n=10).exit_reason,"incomplete")
    def test_entry_gap(self): self.assertEqual(run(opening=98).exit_reason,"invalid")
    def test_exit_gap(self): self.assertEqual(run(gap=96).exit_price,96)
    def test_sl(self): self.assertFalse(barriers(frame(),np.array([99]),1,C)[2][0])
    def test_tp(self):
        f = frame()
        f["resistance_1"] = 101
        self.assertFalse(barriers(f,np.array([102]),1,replace(C,target="sr"))[2][0])
    def test_methods(self):
        f = frame()
        for k in ["last_swing_low","support_1","vp_val"]: f[k] = 98
        for k in ["last_swing_high","resistance_1","vp_vah"]: f[k] = 102
        for method in ("fixed","atr","swing","sr","profile","hybrid"):
            for d in (-1,1):
                sl,tp,ok = barriers(f,np.array([100]),d,replace(C,target=method,stop=method))
                self.assertTrue(ok[0])
                self.assertGreater(d*(tp[0,0]-sl[0]),0)
    def test_spot_short(self):
        with self.assertRaises(ValueError): list(candidates(frame(),"spot",-1))
    def test_funding(self):
        e = np.array([0,100,200]),np.array([1,2,3]),np.zeros(3,bool)
        for d in (-1,1):
            x = settlements(np.array([0]),np.array([100]),e,d,np.array([100]),False)
            self.assertAlmostEqual(x[0],.02*d)
    def test_funding_time(self):
        e = np.array([0,100]),np.array([1,2]),np.zeros(2,bool)
        self.assertEqual(settlements(np.array([0]),np.array([99]),e,1,np.array([100]),False)[0],0)
    def test_commission(self): self.assertAlmostEqual(run().commission_cost,.0008)
    def test_spread(self): self.assertAlmostEqual(run().spread_cost,.0002)
    def test_slippage(self): self.assertAlmostEqual(run().net_return,-.0012)
    def test_excursions(self):
        r = run(high=110,low=99.1,gap=50)
        self.assertEqual((r.mfe_percent,r.mae_percent),(2,0))
    def test_isolation(self):
        f = frame()
        copy = f.copy()
        list(candidates(f,"futures",1))
        pd.testing.assert_frame_equal(copy,f)
    def test_leak(self):
        with self.assertRaises(ValueError): matrix(frame().assign(label=1),"futures")
    def test_eligibility(self):
        self.assertEqual(len(dict((k,i) for k,i,_ in candidates(frame(),"futures",1))["trend"]),1)
    def test_stable(self):
        t = pd.Series([900000,1800000])
        self.assertEqual(ids("spot","S",1,"a",t)[0],ids("spot","S",1,"a",t[:1])[0])
    def test_prefix_mutation(self):
        f = frame(5)
        def first(x): return [(k,list(i[i<3])) for k,i,_ in candidates(x,"futures",1)]
        before = first(f[:3])
        self.assertEqual(before,first(f))
        f.iloc[3:] = -10
        self.assertEqual(before,first(f))
    def test_chunks(self):
        x = np.arange(14,80)*60000,np.full((66,4),100.),np.ones(66)
        def calc(f): return simulate(f,x,None,"spot","S",1,C)
        f = frame(3)
        pd.testing.assert_frame_equal(calc(f),pd.concat([calc(f[:1]),calc(f[1:])]))
    def test_resume(self):
        with TemporaryDirectory() as t:
            p = Path(t)/"a"
            p.write_text("old")
            j = dict(signature=1,outputs={str(p):digest(p)})
            self.assertTrue(reusable(j,1))
            p.write_text("new")
            self.assertFalse(reusable(j,1))
    def test_atomic(self):
        with TemporaryDirectory() as t:
            a,b = Path(t)/"a",Path(t)/"b"
            a.write_text("old")
            pairs = pending([a,b])
            pairs[0][0].write_text("new")
            with self.assertRaises(OSError): commit(pairs)
            self.assertEqual(a.read_text(),"old")
    def test_boundary(self):
        self.assertEqual(run().entry_time,960000)
        self.assertEqual(run(c=replace(C,latency_ms=0)).entry_time,900000)

