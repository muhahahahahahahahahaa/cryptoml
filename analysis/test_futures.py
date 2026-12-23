"""Deterministic unit fixtures, no remote downloads."""
from unittest import TestCase
from unittest.mock import patch,Mock
from pathlib import Path
from tempfile import TemporaryDirectory
import io
import zipfile
import hashlib
import numpy as np
import pandas as pd
import httpx
from analysis.futures import validate,aggregate,align,compare
from collectors.futures_metadata import resolve
from collectors.futures_rest import pages,Public,Failure,delay
from collectors.futures_archive import unpack,fetch
from collectors.futures_metrics import epoch,parse
from collectors.futures_config import atomic,space
from collectors.futures_history import gaps,select
from collectors.futures_resume import cached,publish

T = 1704067200000
M = 60000
META = dict(futures_symbol="BTCUSDT",onboard_date=T)


def bars(n=6):
    return parse("klines","BTCUSDT",[[T+i*M,2,3,1,2,4,T+(i+1)*M-1,8,3,2,4,0] for i in range(n)])


def archive():
    out = io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        z.writestr("x.csv","verified")
    return out.getvalue()


class Contract(TestCase):
    def test_mapping(self):
        row = dict(symbol="1000SHIBUSDT",pair="1000SHIBUSDT",baseAsset="1000SHIB",quoteAsset="USDT",
            marginAsset="USDT",contractType="PERPETUAL",status="TRADING",onboardDate=T,
            filters=[dict(filterType="PRICE_FILTER",tickSize=".1"),dict(filterType="LOT_SIZE",stepSize="1",minQty="1"),
                     dict(filterType="MIN_NOTIONAL",notional="5")])
        self.assertEqual(resolve(dict(symbols=[row]),"SHIBUSDT")["contract_multiplier"],1000)
        with self.assertRaises(ValueError):
            resolve(dict(symbols=[row]),"BTCUSDT")

    def test_basis(self):
        f = bars()
        s = f.assign(close=1.)
        result = compare(f,s,f,f,1)
        self.assertEqual(result.basis_percent[0],100)
        self.assertEqual(result.basis_absolute[0],1)
        self.assertEqual(result.mark_index_spread[0],0)

    def test_normalize(self):
        f = bars()
        result = compare(f,f.assign(close=.002),f,f,1000)
        self.assertTrue(result.basis_absolute.eq(0).all())

    def test_missing_spot(self):
        f = bars()
        self.assertTrue(np.isnan(compare(f,f.iloc[1:],f,f,1).basis_percent[0]))

    def test_future(self):
        f = bars()
        f.loc[1,"available_time"] += 1
        self.assertTrue(np.isnan(compare(f,f,f,f,1).spot_close[1]))

    def test_stale(self):
        self.assertTrue(np.isnan(align([T+7*M],bars(),"close",100)[0]))

    def test_alignment(self):
        for k in ("open_interest","global_accounts","top_accounts","top_positions","taker_ratio","funding_rate"):
            f = pd.DataFrame({"event_time":[T],"available_time":[T+M],k:[3.]})
            a = align([T,T+M,T+2*M],f,k,M-1)
            np.testing.assert_allclose(a,[np.nan,3,np.nan])

    def test_funding_change(self):
        f = parse("funding","BTCUSDT",f"{T},8,.01\n{T+4*3600000},4,.02".encode(),True)
        self.assertFalse(validate(f,"funding",META,T+86400000).sequence_break[1])

    def test_metrics(self):
        f = parse("taker_ratio","BTCUSDT",[dict(timestamp=T,buySellRatio="2")])
        self.assertEqual(f.available_time[0],T+300000)

    def test_wrong_identity(self):
        with self.assertRaises(Failure):
            parse("metrics","BTCUSDT",b"2024-01-01 00:00:00,ETHUSDT,1,1,1,1,1,1",True)


class Quality(TestCase):
    def check(self,f,kind="klines"):
        return validate(f,kind,META,T+100*M)

    def test_duplicate(self):
        self.assertTrue(self.check(pd.concat([bars(),bars()],ignore_index=True)).duplicate[6])

    def test_listing(self):
        self.assertFalse(validate(bars(),"klines",dict(META,onboard_date=T+1),T+100*M).valid[0])

    def test_closed(self):
        self.assertEqual(validate(bars(),"klines",META,T+M).valid.sum(),1)

    def test_mark(self):
        self.assertTrue(self.check(bars().assign(volume=0),"mark_price").valid.all())

    def test_index(self):
        self.assertFalse(self.check(bars().assign(close=-1),"index_price").valid.any())

    def test_premium(self):
        self.assertTrue(self.check(bars().assign(low=-2,open=-1,close=-1),"premium_index").valid.all())

    def test_flat(self):
        self.assertTrue(self.check(bars().assign(high=2,low=2)).valid.all())

    def test_taker(self):
        self.assertFalse(self.check(bars().assign(taker_buy_volume=10)).valid.any())

    def test_gaps(self):
        self.assertEqual(gaps([T,T+4*M],T,T+5*M,M),[(T+M,T+4*M)])

    def test_segment(self):
        self.assertEqual(self.check(bars().drop(1)).segment.iloc[-1],2)

    def test_incomplete(self):
        a = aggregate(bars().drop(1),"5m")
        self.assertFalse(a.complete.any())
        self.assertTrue(a.close.isna().all())

    def test_aggregate(self):
        self.assertEqual(aggregate(bars(),"5m").volume[0],20)

    def test_incremental(self):
        f = bars()
        pd.testing.assert_frame_equal(aggregate(f,"5m"),aggregate(pd.concat([f[:2],f[2:]]),"5m"))

    def test_epoch(self):
        self.assertEqual(epoch(pd.Series([T*1000]))[0],T)


class Reliability(TestCase):
    def test_zip(self):
        raw = archive()
        self.assertEqual(unpack(raw,hashlib.sha256(raw).hexdigest()),b"verified")

    def test_corrupt(self):
        with self.assertRaises(Failure):
            unpack(b"wrong",hashlib.sha256(b"wrong").hexdigest())

    def test_hash(self):
        with self.assertRaises(Failure):
            unpack(archive(),"0"*64)

    def test_pages(self):
        c = Mock()
        c.api.return_value = []
        self.assertEqual(len(list(pages(c,"klines","BTCUSDT",T,T+1000*M))),3)
        self.assertEqual(c.api.call_args.kwargs["startTime"],T+998*M)

    def test_archive_selection(self):
        a = {"2024-01":1,"2024-01-01":2}
        self.assertEqual(select(a,"2024-01"),{"2024-01":1})

    def test_rate(self):
        with TemporaryDirectory() as folder,patch("collectors.futures_rest.ROOT",Path(folder)):
            client = Public()
            for code in (404,429,418):
                client.blocked = 0
                with patch.object(client.client,"get",return_value=httpx.Response(code,headers={"Retry-After":"90"})):
                    with self.assertRaises(Failure) as caught:
                        client.get("https://data.binance.vision/x")
                    self.assertEqual(caught.exception.status,"unavailable_archive" if code==404 else "rate_limited")
            client.close()

    def test_space(self):
        with self.assertRaises(OSError):
            space(10**20)

    def test_rollback(self):
        with TemporaryDirectory() as folder:
            p = Path(folder)/"data"
            p.write_bytes(b"original")
            with self.assertRaises(ValueError):
                atomic(p,lambda x:int("bad"))
            self.assertEqual(p.read_bytes(),b"original")

    def test_checkpoint(self):
        with TemporaryDirectory() as folder,patch("collectors.futures_config.ROOT",Path(folder)),patch(
                "collectors.futures_resume.ROOT",Path(folder)):
            args = ("klines","BTCUSDT","2024-01",{},T)
            publish(bars(),*args,[],[],0)
            self.assertIsNotNone(cached(*args))
            self.assertIsNone(cached(*args[:-1],T+1))

    def test_paths(self):
        from collectors.futures_config import ROOT
        from collectors.historical import DATA
        self.assertEqual(ROOT,DATA/"futures")

