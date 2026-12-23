from pathlib import Path
from dataclasses import dataclass
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT/"data"/"ml"
REPORT = ROOT/"reports"
VARIANTS = ("spot_long","futures_technical_long","futures_technical_short","futures_enriched_long","futures_enriched_short")
PRIMARY = "atr-risk-16b-v1"

def ms(date):
    return pd.Timestamp(date,tz="UTC").value//1000000

@dataclass(frozen=True)
class Settings:
    minimum_training_months: int = 24
    validation_months: int = 6
    step_months: int = 6
    final_holdout_months: int = 12
    final_end: str = "2026-12-01"
    start: str = "2017-06-01"
    rolling_months: int = 0
    safety_ms: int = 0
    correlation_threshold: float = .95
    high_missing_threshold: float = .80
    near_zero: float = 1e-14
    sample_per_symbol: int = 384

    @property
    def lock(self):
        return ms(pd.Timestamp(self.final_end)-pd.DateOffset(months=self.final_holdout_months))

CFG = Settings()
