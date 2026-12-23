"""Closed Binance Spot bars in UTC epoch milliseconds. See analysis/candlestick.md."""
from dataclasses import dataclass
import time

import numpy as np
import pandas as pd

INPUTS = ["open_time", "close_time", "open", "high", "low", "close", "volume"]
PATTERNS = tuple("""
doji dragonfly_doji gravestone_doji long_legged_doji hammer inverted_hammer
hanging_man shooting_star bullish_engulfing bearish_engulfing bullish_harami
bearish_harami morning_star evening_star three_white_soldiers three_black_crows
piercing_line dark_cloud_cover tweezer_bottom tweezer_top bullish_marubozu
bearish_marubozu spinning_top three_inside_up three_inside_down
""".split())
FEATURE_COUNT = 49 + len(PATTERNS)
DAY = 86_400_000
STEPS = {"1m": 60000, "5m": 300000, "15m": 900000, "30m": 1800000,
         "1h": 3600000, "4h": 14400000, "1d": DAY, "1w": 7*DAY}


@dataclass(frozen=True)
class Thresholds:
    trend_bars: int = 5
    trend_return: float = 0.0
    doji: float = 0.10
    small: float = 0.30
    long: float = 0.55
    full: float = 0.90
    tiny: float = 0.05
    short: float = 0.15
    leg: float = 0.35
    tail: float = 0.60
    tail_multiple: float = 2.0
    tolerance: float = 0.10
    harami_ratio: float = 0.60

    def __post_init__(self):
        if not isinstance(self.trend_bars, int) or self.trend_bars < 2:
            raise ValueError("trend_bars must be an integer >= 2")
        if not (0 <= self.doji < self.small < self.long < self.full <= 1
                and 0 <= self.tiny <= self.short < self.leg <= 0.5 < self.tail <= 1
                and 0 <= self.tolerance < 1 and 0 < self.harami_ratio < 1
                and 0 <= self.trend_return < np.inf and 0 < self.tail_multiple < np.inf):
            raise ValueError("Invalid pattern thresholds")

    @property
    def overlap(self):
        return self.trend_bars + 2


def timestamps(frame, interval, as_of_ms):
    """Validate each bar independently. Weekly origin is Monday 1970-01-05."""
    t, end = (frame[k].to_numpy(dtype=float, na_value=np.nan) for k in INPUTS[:2])
    valid = np.isfinite(t) & np.isfinite(end) & (t >= 0) & (end < as_of_ms)
    if interval in ("1M", "1mo"):
        dt = pd.to_datetime(np.where(valid, t, np.nan), unit="ms", utc=True)
        start = dt.is_month_start & (t % DAY == 0)
        following = (dt + pd.offsets.MonthBegin(1)).as_unit("ms").asi8
        valid &= start & (end == following - 1)
    else:
        step = STEPS[interval]
        origin = 4 * DAY if interval == "1w" else 0
        valid &= ((t - origin) % step == 0) & (end == t + step - 1)
    return t, end, valid


def detect_patterns(frame, interval, config=Thresholds(), *, as_of_ms=None):
    """One nullable Int8 per pattern at the last bar of its window, in input order."""
    if as_of_ms is None:
        as_of_ms = time.time_ns() // 1_000_000
    t, end, good = timestamps(frame, interval, as_of_ms)
    o, h, l, c, v = (frame[k].to_numpy(dtype=float, na_value=np.nan) for k in INPUTS[2:])
    top, bottom = np.maximum(o, c), np.minimum(o, c)
    r, b = h-l, top-bottom
    u, d = h-top, bottom-l
    for x in (o, h, l, c, v):
        good &= np.isfinite(x)
    good &= (v > 0) & (l > 0) & (r > 0) & (u >= 0) & (d >= 0)
    # Break history on a gap. A duplicate/backward open is invalid itself.
    good[1:] &= ~(t[1:] <= t[:-1])
    linked = good.copy()
    linked[1:] &= good[:-1] & (t[1:] == end[:-1] + 1)
    linked[:1] = False
    pos = np.arange(len(frame))
    run = np.where(good, pos - np.maximum.accumulate(np.where(linked, 0, pos)) + 1, 0)

    def prev(x, n=1):
        y = np.zeros_like(x)
        y[n:] = x[:-n]
        return y

    p = config
    up, down = c > o, c < o
    small, large = b <= p.small*r, b >= p.long*r
    doji = b <= p.doji*r
    long_low = (d >= p.tail*r) & (d >= p.tail_multiple*b)
    long_high = (u >= p.tail*r) & (u >= p.tail_multiple*b)
    lower = small & ~doji & long_low & (u <= p.short*r)
    upper = small & ~doji & long_high & (d <= p.short*r)
    out = {}

    def emit(name, match, length=1, trend=0):
        need = length
        if trend:
            need += p.trend_bars
            start = prev(c, need-1)
            match = match & (trend * (prev(c, length)-start) > p.trend_return * start)
        out[name] = pd.arrays.IntegerArray(match.astype(np.int8), run < need)

    emit("doji", doji)
    emit("dragonfly_doji", doji & (u <= p.tiny*r) & long_low)
    emit("gravestone_doji", doji & (d <= p.tiny*r) & long_high)
    emit("long_legged_doji", doji & (u >= p.leg*r) & (d >= p.leg*r))
    emit("hammer", lower, 1, -1)
    emit("inverted_hammer", upper, 1, -1)
    emit("hanging_man", lower, 1, 1)
    emit("shooting_star", upper, 1, 1)
    emit("spinning_top", small & ~doji & (u >= p.small*r) & (d >= p.small*r))
    full = (b >= p.full*r) & (u <= p.tiny*r) & (d <= p.tiny*r)
    emit("bullish_marubozu", up & full)
    emit("bearish_marubozu", down & full)

    engulf = (bottom <= prev(bottom)) & (top >= prev(top)) & (b > prev(b))
    inside = ((bottom >= prev(bottom)) & (top <= prev(top)) &
              (b <= p.harami_ratio*prev(b)) & prev(large))
    # Reflect prices for the bearish rules. In oriented space a reversal rises.
    for sign, prefix, star, trio, pierce, tweezer, confirm in (
        (1, "bullish", "morning_star", "three_white_soldiers", "piercing_line",
         "tweezer_bottom", "three_inside_up"),
        (-1, "bearish", "evening_star", "three_black_crows", "dark_cloud_cover",
         "tweezer_top", "three_inside_down"),
    ):
        a, z = sign*o, sign*c
        rising, falling = z > a, z < a
        reverse = rising & prev(falling)
        wick, extreme = (u, l) if sign == 1 else (d, h)
        harami = reverse & inside
        emit(prefix+"_engulfing", reverse & engulf, 2, -sign)
        emit(prefix+"_harami", harami, 2, -sign)
        emit(confirm, prev(harami) & rising & (z > prev(a, 2)), 3, -sign)
        midpoint = (a+z)/2
        # Replace session gaps by proximity to the prior body edge.
        near = a <= prev(z + p.tolerance*r)
        emit(pierce, reverse & prev(large) & near &
             (z > prev(midpoint)) & (z < prev(a)), 2, -sign)
        star_edge = np.minimum(a, z)
        emit(star, prev(falling & large, 2) & prev(small) &
             (prev(np.maximum(a, z)) <= prev(z + p.tolerance*r, 2)) &
             (a <= prev(star_edge + b) + p.tolerance*prev(r, 2)) &
             rising & large & (z > prev(midpoint, 2)), 3, -sign)
        strong = rising & large & (wick <= p.short*r)
        step = (z > prev(z)) & (a >= prev(a)) & (a <= prev(z))
        emit(trio, strong & prev(strong) & prev(strong, 2) & step & prev(step), 3, -sign)
        emit(tweezer, reverse & (np.abs(extreme-prev(extreme)) <=
                                 p.tolerance*np.minimum(r, prev(r))), 2, -sign)
    return pd.DataFrame(out, index=frame.index, columns=PATTERNS)


class PatternStream:
    """Feed chronological, append-only blocks of one symbol/interval. Keep bounded context."""
    def __init__(self, interval, config=Thresholds(), *, as_of_ms=None):
        self.interval = interval
        self.config = config
        self.as_of_ms = as_of_ms
        self.history = None

    def update(self, block):
        bars = block[INPUTS]
        joined = bars if self.history is None else pd.concat([self.history, bars])
        result = detect_patterns(joined, self.interval, self.config, as_of_ms=self.as_of_ms)
        # One extra predecessor is needed to reject a repeated timestamp at the boundary.
        self.history = joined.tail(self.config.overlap + 1).copy()
        return result.iloc[len(joined)-len(block):].copy()

