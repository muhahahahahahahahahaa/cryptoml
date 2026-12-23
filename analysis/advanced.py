"""Causal trend, flow and training features. Inputs are ordered, closed bars."""
import numpy as np
import pandas as pd


def supertrend(df, atr, multiplier=3):
    midpoint = (df.high + df.low) / 2
    upper = (midpoint + multiplier * atr).to_numpy()
    lower = (midpoint - multiplier * atr).to_numpy()
    closes = df.close.to_numpy()
    line = np.full(len(df), np.nan)
    direction = np.full(len(df), np.nan)
    start = atr.first_valid_index()
    if start is None:
        return line, direction
    i = df.index.get_loc(start)
    top, bottom = upper[i], lower[i]
    trend = -1
    for j in range(i, len(df)):
        if j > i:
            if upper[j] < top or closes[j-1] > top:
                top = upper[j]
            if lower[j] > bottom or closes[j-1] < bottom:
                bottom = lower[j]
            if trend < 0 and closes[j] > top:
                trend = 1
            elif trend > 0 and closes[j] < bottom:
                trend = -1
        line[j] = bottom if trend > 0 else top
        direction[j] = trend
    return line, direction


def ichimoku(df):
    def midpoint(n):
        return (df.high.rolling(n).max() + df.low.rolling(n).min()) / 2

    df["ichimoku_tenkan"] = midpoint(9)
    df["ichimoku_kijun"] = midpoint(26)
    # The cloud displayed at t was calculated 26 bars earlier.
    df["ichimoku_span_a"] = ((df.ichimoku_tenkan + df.ichimoku_kijun) / 2).shift(26)
    df["ichimoku_span_b"] = midpoint(52).shift(26)


def cci(typical, period=20):
    # Bound temporary memory even on multi-million-row minute histories.
    values = typical.to_numpy()
    result = np.full(len(values), np.nan)
    if len(values) >= period:
        windows = np.lib.stride_tricks.sliding_window_view(values, period)
        for i in range(0, len(windows), 32768):
            block = windows[i:i+32768]
            centered = block - block.mean(axis=1)[:, None]
            mad = np.abs(centered).mean(axis=1)
            target = result[i+period-1:i+period-1+len(block)]
            np.divide(centered[:, -1], 0.015 * mad, out=target, where=block.max(axis=1) > block.min(axis=1))
    return result


def flows(df):
    typical = (df.high + df.low + df.close) / 3
    change = typical.diff()
    money = typical * df.volume
    positive = money.where(change > 0, 0).mask(change.isna()).rolling(14).sum()
    negative = money.where(change < 0, 0).mask(change.isna()).rolling(14).sum()
    total = positive + negative
    df["mfi_14"] = (100 * positive / total.where(total > 0)).clip(0, 100)
    spread = df.high - df.low
    multiplier = ((2 * df.close - df.high - df.low) / spread.where(spread > 0)).fillna(0)
    volume = df.volume.rolling(20).sum()
    df["cmf_20"] = (multiplier * df.volume).rolling(20).sum() / volume.where(volume > 0)
    df["cci_20"] = cci(typical)
    df["volume_delta"] = 2 * df.taker_buy_volume - df.volume


def training_features(df):
    price = df.close.where(df.close > 0)
    df["return_1"] = price.pct_change(fill_method=None)
    df["return_5"] = price.pct_change(5, fill_method=None)
    df["body_size"] = (df.close - df.open).abs()
    df["upper_wick"] = df.high - np.maximum(df.open, df.close)
    df["lower_wick"] = np.minimum(df.open, df.close) - df.low
    average = df.volume.shift(1).rolling(20).mean()
    df["volume_ratio"] = df.volume / average.where(average > 0)
    df["buy_pressure"] = df.taker_buy_volume / df.volume.where(df.volume > 0)
    df["sell_pressure"] = 1 - df.buy_pressure
    df["distance_ema_200"] = 100 * (price / df.ema_200.where(df.ema_200 > 0) - 1)
    df["atr_percent"] = 100 * df.atr_14 / price
    df["historical_volatility_20"] = np.log(price).diff().rolling(20).std(ddof=1)
