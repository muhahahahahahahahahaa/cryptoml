import unittest

import numpy as np
import pandas as pd

from analysis.candlestick import PATTERNS, PatternStream, Thresholds, detect_patterns


def bars(values):
    f = pd.DataFrame(values, columns=["open", "high", "low", "close"], dtype=float)
    f["volume"] = 1.
    f["open_time"] = np.arange(len(f))*60000
    f["close_time"] = f.open_time+59999
    return f


def falling():
    return [(x+1, x+2, x-1, x) for x in range(118, 108, -2)]


def mirror(rows):
    return [(220-o, 220-l, 220-h, 220-c) for o,h,l,c in rows]


first = (110, 111, 99, 100)
inside = [first, (101, 105, 100, 104)]
examples = {
    "doji": [(100, 106, 96, 100)],
    "dragonfly_doji": [(100, 100, 90, 100)],
    "gravestone_doji": [(100, 110, 100, 100)],
    "long_legged_doji": [(100, 105, 95, 100)],
    "spinning_top": [(99, 105, 95, 101)],
    "bullish_marubozu": [(100, 110, 100, 110)],
    "bearish_marubozu": [(110, 110, 100, 100)],
}
pairs = [
    ("hammer", "hanging_man", [(100,103,93,102)]),
    ("inverted_hammer", "shooting_star", [(100,109,99,102)]),
    ("bullish_engulfing", "bearish_engulfing", [first,(100,113,99,112)]),
    ("bullish_harami", "bearish_harami", inside),
    ("morning_star", "evening_star", [first,(100,102,97,99),(99,109,98,108)]),
    ("three_white_soldiers", "three_black_crows",
     [(100,109,99,108),(107,116,106,115),(114,123,113,122)]),
    ("piercing_line", "dark_cloud_cover", [first,(100,108,99,107)]),
    ("tweezer_bottom", "tweezer_top", [first,(100,108,99,107)]),
    ("three_inside_up", "three_inside_down", inside+[(104,113,103,112)]),
]
for bull, bear, shape in pairs:
    examples[bull] = falling()+shape
    examples[bear] = mirror(falling()) + (shape if len(shape)==1 else mirror(shape))


class Patterns(unittest.TestCase):
    def test_positive_and_negative_for_every_pattern(self):
        self.assertEqual(set(examples), set(PATTERNS))
        for name, rows in examples.items():
            with self.subTest(name=name):
                result = detect_patterns(bars(rows), "1m")
                self.assertEqual(result[name].iloc[-1], 1)
                self.assertTrue(all(str(d) == "Int8" for d in result.dtypes))
                negative = mirror(rows[:5])+rows[5:] if len(rows)>1 else [(100,110,95,107)]
                self.assertEqual(detect_patterns(bars(negative), "1m")[name].iloc[-1], 0)

    def test_shape_negatives_and_threshold(self):
        for name, rows in examples.items():
            if len(rows)>1:
                wrong = rows[:-1]+[(150,154,146,150)]
                self.assertEqual(detect_patterns(bars(wrong), "1m")[name].iloc[-1], 0, name)
        f = bars([(100,105,95,102)])
        self.assertEqual(detect_patterns(f, "1m", Thresholds(doji=.21)).doji.iloc[0], 1)
        with self.assertRaises(ValueError):
            Thresholds(trend_bars=1)

    def test_invalid_bars(self):
        for key, value in (("volume",0),("volume",np.nan),("high",np.nan),
                           ("close_time",2),("open_time",1),("low",110)):
            f = bars(examples["morning_star"])
            f.loc[5,key] = value
            result = detect_patterns(f, "1m")
            self.assertTrue(result.iloc[5].isna().all())
            self.assertTrue(pd.isna(result.morning_star.iloc[-1]))
        flat = bars([(100,100,100,100)])
        self.assertTrue(detect_patterns(flat,"1m").isna().all().all())
        f = bars(examples["morning_star"])
        self.assertTrue(detect_patterns(f,"1m",as_of_ms=f.close_time.iloc[-1]).iloc[-1].isna().all())

    def test_boundaries(self):
        for name, rows in examples.items():
            if len(rows)==1:
                continue
            for at in (1,len(rows)-1):
                f = bars(rows)
                f.loc[at:,["open_time","close_time"]] += 60000
                self.assertTrue(pd.isna(detect_patterns(f,"1m")[name].iloc[-1]), name)

    def test_calendar(self):
        for code, freq, start in [("1M","MS","2023-11-01"),("1w","W-MON","2024-01-01")]:
            f = bars(examples["morning_star"])
            times = pd.date_range(start, periods=len(f)+1, freq=freq, tz="UTC").as_unit("ms").asi8
            f["open_time"], f["close_time"] = times[:-1], times[1:]-1
            self.assertEqual(detect_patterns(f,code).morning_star.iloc[-1],1)
            self.assertTrue(pd.isna(detect_patterns(f.drop(index=4),code).morning_star.iloc[-1]))
            f[["open_time","close_time"]] += 86400000
            self.assertTrue(detect_patterns(f,code).isna().all().all())

    def test_prefix_and_future_mutation(self):
        f = bars(sum(examples.values(), []))
        full = detect_patterns(f, "1m")
        for n in (1,5,7,8,25,59,101):
            pd.testing.assert_frame_equal(full.iloc[:n], detect_patterns(f.iloc[:n],"1m"))
        f.loc[51:,"close"] = 1e6
        pd.testing.assert_frame_equal(full.iloc[:51], detect_patterns(f,"1m").iloc[:51])

    def test_chunks_incremental(self):
        f = bars(sum(examples.values(), []))
        f.loc[14:15,["open_time","close_time"]] -= 60000
        f.loc[33:,"open_time"] += 60000
        f.loc[33:,"close_time"] += 60000
        f.loc[90,"volume"] = 0
        for n in (1,7,32,99):
            stream = PatternStream("1m")
            chunks = [stream.update(f.iloc[i:i+n]) for i in range(0,len(f),n)]
            pd.testing.assert_frame_equal(pd.concat(chunks),detect_patterns(f,"1m"))


class Outputs(unittest.TestCase):
    def test_atomic_rejection(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from collectors.pattern_features import publish_base
        with TemporaryDirectory() as folder:
            src, dest = Path(folder)/"base.tmp", Path(folder)/"1m.csv"
            src.write_text("open_time,close_time\n0,59999\n")
            dest.write_bytes(b"existing")
            with self.assertRaises(ValueError):
                publish_base(src, dest)
            self.assertEqual(dest.read_bytes(), b"existing")
            self.assertFalse(list(Path(folder).glob("*.patterns.tmp")))

    def test_pipeline(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from collectors.prepare import prepare, FIELDS
        from collectors.build_history import save
        from collectors import refresh_features
        from analysis.indicators import indicators
        f = bars(sum(examples.values(), []))
        f["quote_asset_volume"] = f.close * f.volume
        f["number_of_trades"] = 10
        f["taker_buy_volume"] = .25
        with TemporaryDirectory() as folder:
            root = Path(folder)
            stem = Path("BTCUSDT/1m")
            prepare(root, stem, f[FIELDS].to_numpy().tolist(), False)
            dest = root/"features"/stem
            csv = pd.read_csv(dest.with_suffix(".csv"), dtype={k:"Int8" for k in PATTERNS})
            self.assertEqual(csv.shape, (len(f),124))
            pd.testing.assert_frame_equal(csv[list(PATTERNS)], detect_patterns(f, "1m"))
            source = (root/"processed"/stem).with_suffix(".parquet")
            save(f[FIELDS], source)
            parquet = dest.with_suffix(".parquet")
            save(indicators(f[FIELDS]), parquet, patterns=True)
            expected = pd.read_parquet(parquet)
            self.assertEqual(expected.shape,(len(f),124))
            with patch.object(refresh_features, "DATA", root):
                refresh_features.refresh(source)
                refresh_features.refresh(source.with_suffix(".csv"))
            pd.testing.assert_frame_equal(expected, pd.read_parquet(parquet))
            pd.testing.assert_frame_equal(expected[list(PATTERNS)], csv[list(PATTERNS)])

    def test_empty_missing_and_duplicate(self):
        f = bars(examples["three_inside_up"])
        self.assertEqual(detect_patterns(f.iloc[:0], "1m").shape, (0,25))
        for stamp in ("open_time", "close_time"):
            bad = f.copy()
            bad.loc[5,stamp] = np.nan
            self.assertTrue(detect_patterns(bad,"1m").iloc[5].isna().all())
            self.assertTrue(pd.isna(detect_patterns(bad,"1m").three_inside_up.iloc[-1]))
        f.loc[6, ["open_time","close_time"]] = f.loc[5, ["open_time","close_time"]]
        self.assertTrue(detect_patterns(f,"1m").iloc[6].isna().all())

    def test_stats(self):
        from collectors.pattern_features import Stats
        f = bars(examples["morning_star"])
        s = Stats("BTCUSDT","1m")
        flags = detect_patterns(f,"1m")
        for i in range(len(f)):
            s.add(f.iloc[i:i+1], flags.iloc[i:i+1])
        record = next(row for row in s.finish() if row["pattern"]=="morning_star")
        self.assertEqual(record["occurrence_percentage"], 100)
        self.assertEqual(record["invalid_or_excluded_windows"], 7)
        self.assertEqual(record["first_occurrence"],record["last_occurrence"])
