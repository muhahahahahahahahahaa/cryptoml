"""Causal structure features. Times are UTC milliseconds. See market_structure.md."""
from dataclasses import dataclass
import time

import numpy as np
import pandas as pd

from analysis.candlestick import INPUTS, timestamps

FLAGS = tuple("""swing_high swing_low higher_high higher_low lower_high lower_low
equal_high equal_low bullish_bos bearish_bos bullish_choch bearish_choch""".split())
VALUES = ("trend_strength", "last_swing_high", "last_swing_low",
          "distance_swing_high", "distance_swing_low")
AGES = ("bars_since_bos", "bars_since_choch")
COLUMNS = (*FLAGS, "market_trend", *VALUES, *AGES)
TOTAL = 74 + len(COLUMNS)
DTYPES = {**dict.fromkeys((*FLAGS, "market_trend"), "Int8"),
          **dict.fromkeys(VALUES, "float64"), **dict.fromkeys(AGES, "Int64")}


@dataclass(frozen=True)
class StructureConfig:
    left_bars: int = 3
    right_bars: int = 3
    atr_period: int = 14
    equal_tolerance_atr: float = 0.10
    breakout_buffer_atr: float = 0.10
    breakout_confirmation: str = "close"

    def __post_init__(self):
        for n in (self.left_bars, self.right_bars, self.atr_period):
            if type(n) is not int or n < 1:
                raise ValueError("Window lengths must be positive integers")
        for value in (self.equal_tolerance_atr, self.breakout_buffer_atr):
            if not np.isfinite(value) or value < 0:
                raise ValueError("ATR thresholds must be finite and nonnegative")
        if self.breakout_confirmation not in ("close", "wick"):
            raise ValueError("Expected close or wick")


def _pivots(x, left, right):
    """Last maximum wins. The result index is the confirmation bar."""
    width = left + right + 1
    result = np.zeros(len(x), dtype=bool)
    if len(x) >= width:
        windows = np.lib.stride_tricks.sliding_window_view(x, width)
        mid = windows[:, left]
        result[width-1:] = ((mid >= windows[:, :left].max(axis=1)) &
                            (mid > windows[:, left+1:].max(axis=1)))
    return result


class StructureStream:
    """One ordered append-only feed per symbol and interval. No prefix recomputation."""
    def __init__(self, interval, config=StructureConfig(), *, as_of_ms=None):
        self.interval, self.config, self.as_of_ms = interval, config, as_of_ms
        self.tail = np.empty((3, 0))
        self.previous_open = self.previous_end = None
        self._reset()

    def _reset(self):
        self.run = 0
        self.atr = 0.
        self.previous_price = None
        self.level = [None, None]
        self.origin = [None, None]
        self.active = [False, False]
        self.vote = [None, None]
        self.score = [0., 0.]
        self.trend = None
        self.bos_at = self.choch_at = None

    def update(self, frame, *, events=False):
        cfg = self.config
        cutoff = self.as_of_ms if self.as_of_ms is not None else time.time_ns()//1_000_000
        t, end, valid = timestamps(frame, self.interval, cutoff)
        o, h, l, c, v = (frame[k].to_numpy(dtype=float, na_value=np.nan) for k in INPUTS[2:])
        for x in (o, h, l, c, v):
            valid &= np.isfinite(x)
        valid &= ((v > 0) & (l > 0) & (h > l) & (h >= np.maximum(o,c)) &
                  (l <= np.minimum(o,c)))
        if len(t):
            valid[1:] &= ~(t[1:] <= t[:-1])
            if self.previous_open is not None and t[0] <= self.previous_open:
                valid[0] = False
            self.previous_open = t[-1]
        self.valid = valid
        left, right = cfg.left_bars, cfg.right_bars
        width = left + right + 1
        offset = self.tail.shape[1]
        full = np.concatenate([self.tail, np.stack([t,h,l])], axis=1)
        self.tail = full[:, -(width-1):].copy()
        highs = _pivots(full[1], left, right)[offset:]
        lows = _pivots(-full[2], left, right)[offset:]
        n = len(frame)
        flags = np.full((13,n), -2, dtype=np.int8)
        values = np.full((5,n), np.nan)
        ages = np.full((2,n), -1, dtype=np.int64)
        log = []
        # The recurrence processes only scalar state. Candidate windows were computed above.
        wick = cfg.breakout_confirmation == "wick"
        for i, (start, finish, hi, lo, price, ok, ph, pl) in enumerate(
                zip(t, end, h, l, c, valid, highs, lows)):
            if not ok or self.previous_end is None or start != self.previous_end + 1:
                self._reset()
            self.previous_end = finish if ok else None
            if not ok:
                continue
            self.run += 1
            last = self.previous_price
            tr = hi-lo if last is None else max(hi-lo, abs(hi-last), abs(lo-last))
            self.previous_price = price
            self.atr += (tr-self.atr)/min(self.run, cfg.atr_period)
            ready = self.run >= cfg.atr_period
            if self.run < width:
                continue
            flags[:2,i] = ph, pl
            if ready:
                flags[8:12,i] = 0
                # Evaluate both possible breaks against the state at the previous close.
                buffer = cfg.breakout_buffer_atr*self.atr
                above = self.active[0] and (hi if wick else price) > self.level[0]+buffer
                below = self.active[1] and (lo if wick else price) < self.level[1]-buffer
                if above or below:
                    prior = self.trend
                    reversal = (prior == 1 and below) or (prior == -1 and above)
                    if above:
                        self.active[0] = False
                    if below:
                        self.active[1] = False
                    if prior in (1,-1):
                        side = int(prior == 1) if reversal else int(prior == -1)
                        event = (10 if reversal else 8) + side
                        flags[event,i] = 1
                        if events:
                            log.append((i, FLAGS[event], self.origin[side], self.level[side]))
                        if reversal:
                            self.choch_at = self.run
                            self.trend = 0
                            self.vote = [None, None]
                        else:
                            self.bos_at = self.run

            pivot_index = offset+i-right
            for side, found in enumerate((ph, pl)):
                old = self.level[side]
                comparable = ready and old is not None
                if comparable:
                    flags[2+side:8:2,i] = 0
                if not found:
                    continue
                level = full[1+side,pivot_index]
                origin = int(full[0,pivot_index])
                if comparable:
                    delta = level-old
                    tolerance = cfg.equal_tolerance_atr*self.atr
                    vote = 1 if delta > tolerance else -1 if delta < -tolerance else 0
                    self.vote[side] = vote
                    self.score[side] = abs(delta)/(self.atr+abs(delta))
                    flags[{1:2, -1:4, 0:6}[vote]+side,i] = 1
                self.level[side], self.origin[side] = level, origin
                self.active[side] = True
                if events:
                    log.append((i, FLAGS[side], origin, level))

            if ph or pl:
                a, b = self.vote
                if a is not None and b is not None:
                    direction = a if a == b else 0
                    # Only enter a trend if the opposing (protected) pivot is still intact.
                    self.trend = direction if self.active[int(direction == 1)] else 0
            if self.trend is not None:
                flags[12,i] = self.trend
                values[0,i] = min(self.score) if self.trend else 0.
            for side, level in enumerate(self.level):
                if level is not None:
                    values[1+side,i] = level
                    values[3+side,i] = (price/level-1)*100
            if self.bos_at is not None:
                ages[0,i] = self.run-self.bos_at
            if self.choch_at is not None:
                ages[1,i] = self.run-self.choch_at

        data = {name: pd.arrays.IntegerArray(a, a == -2)
                for name, a in zip((*FLAGS, "market_trend"), flags)}
        data.update(zip(VALUES, values))
        data.update({name: pd.arrays.IntegerArray(a, a < 0) for name,a in zip(AGES,ages)})
        result = pd.DataFrame(data, index=frame.index)
        if not events:
            return result
        audit = pd.DataFrame(log, columns=["row","event","pivot_open_ms","level"])
        idx = audit.pop("row").to_numpy(dtype=int)
        audit["confirmation_open_ms"] = t[idx].astype("int64")
        audit["confirmation_close_ms"] = end[idx].astype("int64")
        return result, audit


def market_structure(frame, interval, config=StructureConfig(), *, as_of_ms=None):
    return StructureStream(interval, config, as_of_ms=as_of_ms).update(frame)


