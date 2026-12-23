"""Synthetic parity, timing, isolation and storage tests."""
from pathlib import Path
import tempfile
import unittest
import numpy as np
import pandas as pd
from analysis.futures_features import (Config,FIELDS,METRICS,EnrichmentStream,normalize,calculate,
    funding,attach,FuturesVolume,BAR,HOUR)
from analysis.data_quality import Pipeline
from analysis.advanced_volume import VolumeConfig,VolumeStream
from collectors.structure_features import commit
from collectors.verify_futures_features import reusable,digest

T = 1704067200000
CFG = Config(funding_zscore_events=3,funding_percentile_events=3)


def events():
    values = np.arange(50,dtype=float)/10000
    times = T+np.arange(50)*4*HOUR
    return pd.DataFrame(dict(event_time=times,available_time=times+1,funding_rate=values,funding_interval_hours=4))


def inputs(n=600):
    t = np.arange(n)
    d = T+(t+1)*BAR
    price = 100.+np.sin(t/10)+t/50
    a = dict(decision_ms=d,native_close=price*1000,native_volume=t+5.,delta=t*.3,
             quote=t*2.+4,segment=t*0+1,multiplier=t*0+1000)
    for j,k in enumerate([*METRICS,"mark","index","premium","spot_close","spot_quote","spot_delta","spot_volume"]):
        a[k] = t+10.+j
        a[k+"_id"] = t*0+1
    a["spot_close"] = price.copy()
    a["spot_quote"] = a["quote"]/2
    a["spot_volume"] = a["native_volume"]*1000
    a["spot_delta"] = a["delta"]*1000
    a.update(funding(d,events(),CFG))
    return a


def bars(n=160):
    t = T+np.arange(n)*BAR
    c = 100+np.sin(np.arange(n))
    return pd.DataFrame(dict(open_time=t,close_time=t+BAR-1,open=c,high=c+1,low=c-1,close=c,
                            volume=10.,quote_asset_volume=10*c,taker_buy_volume=6.,number_of_trades=3))


class Research(unittest.TestCase):
    def setUp(self):
        self.a = inputs()
        self.x = calculate(self.a,CFG)

    def test_count(self):
        self.assertEqual(len(set(FIELDS)),50)

    def test_percentage(self):
        for n in [1,4,16,96]:
            self.assertAlmostEqual(self.x["oi_change_"+str(n)][n],10*n)

    def test_oi_missing(self):
        self.a["oi"][:40] = np.nan
        x = calculate(self.a)
        self.assertTrue(x.oi_change_4[:44].isna().all())
        self.assertTrue(x.funding_rate[:40].notna().all())

    def test_oi_reference(self):
        v = np.arange(20)+10
        self.assertAlmostEqual(self.x.oi_zscore_20[20],(30-v.mean())/v.std())

    def test_oi_source_reset(self):
        self.a["oi_id"][105:] = 2
        x = calculate(self.a)
        self.assertTrue(x.oi_change_96[105:201].isna().all())
        self.assertTrue(x.global_ls_zscore[105:].notna().all())

    def test_oi_zero(self):
        self.a["oi"][0] = 0
        self.a["native_volume"][2] = 0
        x = calculate(self.a)
        self.assertTrue(np.isnan(x.oi_change_1[1]) and np.isnan(x.oi_volume_ratio[2]))

    def test_freshness(self):
        d = T+np.arange(3)*BAR
        f = pd.DataFrame(dict(event_time=d-300000,available_time=d,open_interest=3.))
        f.loc[1,"available_time"] += 1
        a = dict(decision_ms=d)
        attach(a,f.iloc[:2],"metrics",{"oi":"open_interest"},300000,300000)
        np.testing.assert_allclose(a["oi"],[3,np.nan,np.nan])

    def test_event_dedup(self):
        f = events()
        d = np.array([T+12*HOUR+1])
        a = funding(d,pd.concat([f,f]),CFG)
        self.assertAlmostEqual(a["funding_mean_3"][0],.0002)
        self.assertTrue(np.isnan(a["funding_mean_9"][0]))

    def test_event_delay(self):
        a = funding(np.array([T,T+1,T+4*HOUR]),events(),CFG)
        np.testing.assert_allclose(a["funding_rate"],[np.nan,0,0])

    def test_event_interval_change(self):
        f = events().drop(2).copy()
        f.loc[3,"funding_interval_hours"] = 8
        a = funding(np.array([T+12*HOUR+1]),f,CFG)
        self.assertAlmostEqual(a["funding_mean_3"][0],.0004/3)

    def test_cumulative(self):
        a = funding(np.array([T+24*HOUR+1]),events(),CFG)
        self.assertAlmostEqual(a["funding_cumulative_24h"][0],.0021)

    def test_missing_funding(self):
        a = funding(np.array([T+30*HOUR]),events().iloc[:0],CFG)
        self.assertTrue(np.isnan(a["funding_rate"][0]))

    def test_stale_funding(self):
        a = funding(np.array([T+30*HOUR]),events().iloc[:1],CFG)
        self.assertTrue(a["funding_stale"][0])

    def test_distinct_accounts(self):
        self.assertEqual(self.x.top_vs_global_divergence.iat[1],1)
        self.assertEqual(self.x.position_account_divergence.iat[1],1)
        self.assertTrue(self.x.long_short_imbalance.between(-1,1).all())

    def test_shib(self):
        self.assertEqual(normalize(10,4,1000),(.01,4000))
        np.testing.assert_allclose(self.x.basis_percent,0,atol=1e-12)

    def test_premium(self):
        self.a["premium"] *= -1
        x = calculate(self.a)
        self.assertTrue(x.premium_index.lt(0).all())
        self.assertAlmostEqual(x.mark_index_spread.iat[1],-.001)

    def test_quote(self):
        self.assertTrue(self.x.spot_futures_volume_ratio.eq(2).all())

    def test_cvd(self):
        self.a["spot_cvd"] = self.a["spot_delta"].cumsum()+8e10
        np.testing.assert_allclose(calculate(self.a).spot_futures_cvd_divergence[19:],0,atol=1e-12)

    def test_corr(self):
        np.testing.assert_allclose(self.x.spot_futures_correlation[96:],1,atol=1e-10)
        self.a["spot_close"] = np.exp(np.cos(np.arange(600)/9))
        x = calculate(self.a)
        expected = pd.Series(self.a["spot_close"]).pct_change().rolling(96).corr(pd.Series(self.a["native_close"]).pct_change())
        np.testing.assert_allclose(x.spot_futures_correlation[96:],expected[96:],atol=1e-10)

    def test_constant(self):
        self.a["spot_close"][:] = 5
        self.a["oi"][:] = 1
        x = calculate(self.a)
        self.assertTrue(x.spot_futures_correlation.isna().all() and x.oi_zscore_20.isna().all())

    def test_spot_missing(self):
        self.a["spot_close"][:] = np.nan
        x = calculate(self.a)
        self.assertTrue(x.basis_absolute.isna().all() and x.oi.notna().all())

    def test_future(self):
        for k in ("oi","spot_close","premium","native_close"):
            self.a[k][260:] *= 4
        pd.testing.assert_frame_equal(self.x[:260],calculate(self.a,CFG)[:260])

    def test_prefix(self):
        pd.testing.assert_frame_equal(self.x[:271],calculate({k:v[:271] for k,v in self.a.items()},CFG))

    def test_incremental(self):
        for n in (29,140):
            stream = EnrichmentStream(CFG)
            chunks = [stream.update({k:v[i:i+n] for k,v in self.a.items()}) for i in range(0,600,n)]
            pd.testing.assert_frame_equal(pd.concat(chunks,ignore_index=True),self.x,check_exact=True)

    def test_segment(self):
        self.a["segment"][200:] = 2
        x = calculate(self.a)
        self.assertTrue(x.spot_futures_correlation[200:296].isna().all())


class Technical(unittest.TestCase):
    def test_independent(self):
        f = bars()
        args = ("BTCUSDT","15m",T+200*BAR)
        spot,_ = Pipeline(*args).update(f)
        native,q = Pipeline(*args,market="usdm").update(f)
        pd.testing.assert_frame_equal(spot,native)
        count = 160*15
        minute = np.array([T+np.arange(1,count+1)*60000-1,np.full(count,99.),np.full(count,101.),
                           np.ones(count),np.ones(count)])
        expected = VolumeStream(*args[:2]).update(spot,q,minute)[0]
        actual = FuturesVolume().update(native,q,minute)[0]
        pd.testing.assert_frame_equal(expected,actual)

    def test_identity(self):
        with self.assertRaises(ValueError):
            Pipeline("BTCUSDT","15m",T+200*BAR,market="usdm").update(bars().assign(market="spot"))

    def test_incomplete(self):
        minutes = T+np.arange(15*160)*60000
        f,q = Pipeline("BTCUSDT","15m",T+200*BAR,market="usdm",minutes=np.delete(minutes,17)).update(bars())
        self.assertTrue(q.incomplete[1] and q.restart[2])
        self.assertTrue(np.isnan(f.return_1[2]))

    def test_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"output"
            stage = Path(tmp)/"new"
            p.write_bytes(b"original")
            stage.write_bytes(b"new")
            with self.assertRaises(OSError):
                commit([(stage,p,p.stat()),(stage,Path(tmp)/"second",None)])
            self.assertEqual(p.read_bytes(),b"original")

    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.parquet"
            bars().to_parquet(p)
            files = {"research_enriched":p}
            entry = dict(rows=160,signature="v1",outputs={"research_enriched":digest(p)})
            self.assertTrue(reusable(entry,"v1",files))
            self.assertFalse(reusable(entry,"v2",files))
            p.write_bytes(b"edited")
            self.assertFalse(reusable(entry,"v1",files))

