from pathlib import Path
from dataclasses import dataclass, asdict
import json,hashlib,time,shutil,os
import pandas as pd
import numpy as np
from ml.config import DATA,CFG
from ml.calibration.engine import atomic,save,load,sha,require,fingerprint,ROOT
from ml.calibration.core import PROBS,METHODS,RULE_NAMES

OUT=DATA/'experiments/backtest_v1'
REPORT=Path('reports/backtesting/full')
CAL=ROOT/'full/primary'
LOCK=1764547200000
START=1590969600000
M=60000
DAY=M*1440
SPOT='BTCUSDT ETHUSDT DOGEUSDT SHIBUSDT BNBUSDT XRPUSDT SOLUSDT'.split()
FUT=[s if s!='SHIBUSDT' else '1000SHIBUSDT' for s in SPOT]
PLANS={
 'A':('spot_long','catboost','top1'),
 'B':('spot_long','catboost',.1),
 'C':('spot_long','xgboost',.2),
 'D':('futures_technical_long','lightgbm',.05),
 'E':('spot_long','catboost','mean'),
 'F':('futures_enriched_long','catboost',0.),
 'G':('futures_technical_short','catboost',0.),
 'H':('futures_enriched_short','catboost',0.)}

@dataclass(frozen=True)
class Risk:
    initial:float=1000.
    risk:float=.005
    slots:int=3
    total_risk:float=.02
    daily:float=.02
    leverage:float=1.
    compound:bool=True
    symbol:float=.45
    exposure:float=1.
    cluster:float=.65
    cooldown:int=15
    costs:float=1.
    latency:int=1
    mm:float=.025
    buffer:float=.001
    participation:float=.01
    drawdown:float=.1
    hold:int=240
    stop:float=1.
    target:float=2.
    optimistic:bool=False
    partial:bool=True
    missing_penalty:float=.01

SENS={'risk25':dict(risk=.0025),'risk100':dict(risk=.01),'one':dict(slots=1),'five':dict(slots=5),
      'fixed':dict(compound=False),'lev2':dict(leverage=2.),'lev3':dict(leverage=3.),
      'maintenance5':dict(mm=.05),'maintenance1':dict(mm=.01),'tp_first':dict(optimistic=True),
      'liquidity':dict(participation=.001),'gap':dict(missing_penalty=.03),
      **{f'cost{k}':dict(costs=k) for k in (.5,1.5,2.,3.)},
      **{f'delay{k}':dict(latency=k) for k in (2,5)}}
FREEZE=dict(plans=PLANS,primary=asdict(Risk()),sensitivity=SENS,seed=9300,controls=['A','D'],
            combined='ADH',futures='DH',benchmark='BTC',unfiltered='spot',random=.00462,
            technical='spot mean',regimes='risk>=.01; previous 24h +/- 2%',ruin=.5,lock=LOCK)

def setup():
    require(CFG.lock==LOCK and shutil.disk_usage(DATA).free>12*2**30,'lock/disk')
    REPORT.mkdir(parents=True,exist_ok=True)
    path=OUT/'frozen.json'
    if not path.exists():save(path,FREEZE)
    require(fingerprint(load(path))==fingerprint(FREEZE),'changed configuration')
    return sha(path)

def parquet(f,p):
    atomic(p,lambda q:f.to_parquet(q,index=False,compression='zstd'))

def csv(f,name):
    atomic(REPORT/(name+'.csv'),lambda q:f.to_csv(q,index=False))

def progress(i,n,t):
    elapsed=time.monotonic()-t
    print(f'{i}/{n} {100*i/n:.1f}% {elapsed:.1f}s ETA {elapsed*(n/i-1):.1f}s',flush=True)

