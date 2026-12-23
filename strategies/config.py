from dataclasses import dataclass

@dataclass(frozen=True)
class Experiment:
    bars: int = 16
    stop: str = "atr"
    target: str = "risk"
    stop_factor: float = 1.5
    target_factor: float = 2.
    min_distance: float = .0001
    tick: float = 0.
    latency_ms: int = 1
    entry_fee: float = .0004
    exit_fee: float = .0004
    spread: float = .0002
    slippage: float = .0001

    @property
    def name(self):
        return f"{self.stop}-{self.target}-{self.bars}b-v1"

CONFIGS = tuple(Experiment(n) for n in (4,8,16,32))
# None disables a rule. Each threshold is independent.
RULES = dict(trend=20,pullback=0,breakout=1,retest=1,bounce=1,rejection=1,
             mean=30,volume_breakout=1.5,cvd=1,reversal=1,oi=1,funding=2)

