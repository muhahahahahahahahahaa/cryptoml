"""Closed registry. Never infer predictors from arbitrary column types."""
import json
from pathlib import Path
import pandas as pd
import numpy as np

SCHEMA = json.loads(Path(__file__).with_name("schema.json").read_text())
NAMES = list(SCHEMA)
EVENT = set(NAMES[49:84]+NAMES[114:122]+NAMES[196:226])
EVENT.update(k for k in NAMES if any(x in k for x in ("_bos","_choch","_divergence","_proxy","near_","volume_spike","volume_exhaustion","breakout_confirmation")) and k not in NAMES[266:])
LEVEL = set("""open high low close sma_20 ema_20 ema_50 ema_100 ema_200 bb_lower bb_middle bb_upper
supertrend ichimoku_tenkan ichimoku_kijun ichimoku_span_a ichimoku_span_b vwap_20 last_swing_high last_swing_low
vp_poc vp_vah vp_val vp_hvn_above vp_hvn_below vp_lvn_above vp_lvn_below chart_breakout_level mark_price index_price""".split())
LEVEL.update(k for k in NAMES if k.split("_")[-1] in ("1","2","3") and
             k.split("_")[-2] in ("support","resistance") and "distance" not in k)
CUM = set("cvd obv cumulative_buy_volume cumulative_sell_volume price_volume_trend accumulation_distribution".split())
VOLUME = set("""volume quote_asset_volume taker_buy_volume volume_delta average_trade_size oi oi_value oi_momentum
oi_acceleration cvd_change_5 cvd_change_20 cvd_slope_20 volume_acceleration chaikin_oscillator""".split())
SCALED = set("atr_14 macd macd_signal macd_hist body_size upper_wick lower_wick".split())
IDENTITY = set("""rsi_14 adx_14 stoch_k stoch_d supertrend_direction mfi_14 cmf_20 cci_20 return_1 return_5
volume_ratio buy_pressure sell_pressure distance_ema_200 atr_percent historical_volatility_20 market_trend
trend_strength bars_since_bos bars_since_choch support_strength_1 resistance_strength_1 mtf_trend_score
mtf_trend_alignment mtf_trend_conflict mtf_rsi_mean mtf_adx_mean inside_value_area delta_ratio delta_zscore
relative_volume_50 volume_zscore_20 volume_zscore_50 volume_percentile trade_count_ratio""".split())
IDENTITY.update("tf"+tf+"_"+k for tf in ("30m","1h","4h") for k in ("market_trend","rsi_14","adx_14","atr_percent","volume_ratio"))
EXTRA = set("""oi_change_1 oi_change_4 oi_change_16 oi_change_96 oi_zscore_20 oi_zscore_96 oi_volume_ratio
price_oi_regime funding_rate funding_change funding_mean_3 funding_mean_9 funding_zscore funding_percentile
funding_cumulative_24h funding_age_minutes global_long_short_ratio global_ls_change global_ls_zscore top_account_ratio
top_account_change top_position_ratio top_position_change top_vs_global_divergence position_account_divergence
long_short_imbalance basis_percent basis_change basis_zscore basis_percentile mark_index_spread_percent
premium_index premium_change premium_zscore taker_buy_sell_ratio taker_ratio_change taker_ratio_zscore
spot_futures_return_diff spot_futures_volume_ratio spot_futures_cvd_divergence spot_futures_correlation
spot_futures_volatility_ratio""".split())
ALLOW = IDENTITY|EXTRA|EVENT|SCALED|(LEVEL-{"close","mark_price","index_price"})
FORBIDDEN = set("""exit_price exit_time label_end_time entry_time scheduled_entry_time signal_time future_return
trade_outcome tp_hit sl_hit time_to_tp time_to_sl time_to_tp1 time_to_tp2 time_to_tp3 mfe mae mfe_r mae_r
future_funding future_price future_labels funding_cost commission_cost spread_cost slippage_cost gross_r_multiple
simulated_entry_price reference_entry_price stop_loss tp1 tp2 tp3 exit_reason outcome_row""".split())
TARGET = set("label primary net_return gross_return net_r_multiple mfe_percent mae_percent holding_minutes".split())
assert ALLOW<=set(NAMES) and not ALLOW&(FORBIDDEN|TARGET)

def kind(k):
    if k in EVENT: return "event"
    if k in LEVEL: return "price level"
    if k in CUM: return "cumulative"
    if k in VOLUME: return "volume level"
    if k in ("open_time","close_time","decision_time"): return "timestamp"
    if k.endswith(("market_trend","direction","regime")): return "categorical"
    if "count" in k or "touches" in k or "bars_since" in k: return "ordinal"
    if k in TARGET: return "target"
    if k in FORBIDDEN: return "forbidden future information"
    if SCHEMA.get(k)=="int8": return "binary"
    if k in ("market","symbol","strategy_id","candidate_id","barrier_config_id"): return "identifier"
    if k in ("timeframe","direction","reason","bars"): return "metadata"
    if k in ("valid","eligible","comparable","segment"): return "quality flag"
    return "continuous numeric"

def registry():
    other = sorted(FORBIDDEN|TARGET|set("decision_time market symbol strategy_id candidate_id barrier_config_id timeframe direction reason bars valid eligible comparable segment".split()))
    return pd.DataFrame([dict(feature=k,category=kind(k),allowed=k in ALLOW,dtype=SCHEMA.get(k),
                transform="excluded" if k not in ALLOW else "x/close-1" if k in LEVEL else
                "x/close" if k in SCALED else "identity") for k in NAMES+other])

def check(columns):
    if len(set(columns))!=len(columns) or set(columns)-ALLOW:
        raise ValueError("Unknown, duplicate or prohibited predictor")

def transform(f):
    cols = [k for k in f if k in ALLOW]
    check(cols)
    x = f[cols].astype("float64")
    for k in cols:
        if k in LEVEL|SCALED:
            x[k] = x[k]/f.close-(1 if k in LEVEL else 0)
    if np.isinf(x.to_numpy()).any():
        raise ValueError("Infinite predictor")
    return x
