"""Trailing indicators. Missing warm-up values are deliberately preserved."""
import pandas as pd
from analysis.advanced import flows, ichimoku, supertrend, training_features


def wilder(series, period=14):
    valid = series.dropna()
    if len(valid) < period:
        return pd.Series(float("nan"), index=series.index)
    seeded = valid.iloc[period - 1:].copy()
    seeded.iloc[0] = valid.iloc[:period].mean()
    return seeded.ewm(alpha=1 / period, adjust=False).mean().reindex(series.index)


def base_indicators(df):
    high, low, close, volume = (df[col] for col in ("high", "low", "close", "volume"))
    out = df.copy()
    delta = close.diff()
    gain = wilder(delta.clip(lower=0))
    loss = wilder(-delta.clip(upper=0))
    out["sma_20"] = close.rolling(20).mean()
    out["ema_20"] = close.ewm(span=20, adjust=False, min_periods=20).mean()
    out["rsi_14"] = (100 * gain / (gain + loss)).mask((gain + loss) == 0, 50)
    fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
    out["macd"] = fast - slow
    out["macd_signal"] = out.macd.ewm(span=9, adjust=False, min_periods=9).mean()
    out["macd_hist"] = out.macd - out.macd_signal
    width = 2 * close.rolling(20).std(ddof=0)
    out["bb_middle"] = out.sma_20
    out["bb_upper"] = out.sma_20 + width
    out["bb_lower"] = out.sma_20 - width
    tr = pd.concat([high - low, (high - close.shift()).abs(),
                    (low - close.shift()).abs()], axis=1).max(axis=1)
    out["atr_14"] = wilder(tr)
    total = volume.rolling(20).sum()
    out["vwap_20"] = df.quote_asset_volume.rolling(20).sum() / total.where(total > 0)
    direction = (delta > 0).astype(int) - (delta < 0).astype(int)
    out["obv"] = (volume * direction).cumsum()
    up, down = high.diff(), -low.diff()
    plus = wilder(up.where((up > down) & (up > 0), 0).mask(up.isna()))
    minus = wilder(down.where((down > up) & (down > 0), 0).mask(down.isna()))
    dx = (100 * (plus - minus).abs() / (plus + minus)).mask(plus + minus == 0, 0)
    out["adx_14"] = wilder(dx)
    bottom = low.rolling(14).min()
    spread = high.rolling(14).max() - bottom
    out["stoch_k"] = 100 * (close - bottom) / spread.where(spread > 0)
    out["stoch_d"] = out.stoch_k.rolling(3).mean()
    return out, wilder(tr, 10)


def indicators(df):
    out, atr_10 = base_indicators(df)
    for period in (50, 100, 200):
        out[f"ema_{period}"] = df.close.ewm(span=period, adjust=False, min_periods=period).mean()
    out["supertrend"], out["supertrend_direction"] = supertrend(df, atr_10)
    ichimoku(out)
    flows(out)
    training_features(out)
    return out
