"""Immutable development validation protocol."""
from pathlib import Path
import numpy as np
import pandas as pd
import time,shutil,psutil,json
from backtesting.config import (Risk,OUT,PLANS,CAL,START,LOCK,DAY,M,SPOT,FUT,atomic,load,save,
    sha,require,fingerprint,parquet,progress,asdict)
from backtesting.engine import gate,clock,filters,reconcile
from backtesting.execution import LEDGER,DAILY,REASONS,simulate
from backtesting.markets import N,tapes
from ml.calibration.engine import source_check
import numba
from functools import lru_cache

import os
STAGE=Path(os.environ.get('SV_OUTPUT','.'))
BASE=(STAGE/'data/ml/experiments')/'strategy_validation_v1'
STRATS='ABCD'
FIXED=[0,.025,.05,.075,.1,.15,.2]
PERCENT=[.5,1,2,5,10]
WINDOW=[30,90,180]
PROTOCOL=dict(lock=LOCK,fixed=FIXED,percent=PERCENT,windows=WINDOW,min_scores=500,hybrid_min=.05,
    regime='previous 24h +/-2%, risk >=1%, trailing 24h quote median',seed=9300,
    universe=['A','B','C','D','fixed0','fixed0.025','fixed0.05','fixed0.075','fixed0.15','fixed0.2',
              'p1_90','p2_90','p5_90','positive90','floor90','vol90'],
    selection='At least two prior six-month periods and 40 closed trades. Omit final day of each prior fold. Positive aggregate stressed PnL after doubling historical friction required. Score = average daily Sharpe minus 0.5 cross-fold SD minus 2 times max DD minus annual trades/1000 minus 1/sqrt(trades). Select above zero, else cash. Rolling uses last 3 folds. Carry positions.',
    hybrid='top 1% pooled, positive, minimum 0.05R or separate low/high risk percentiles')
def path(scope):
    return BASE/scope,STAGE/'reports/strategy_validation'/scope

def csv(f,p):
    atomic(p,lambda q:f.to_csv(q,index=False,float_format='%.11g'))

def init(scope):
    require(shutil.disk_usage(OUT).free>10*2**30 and LOCK==1764547200000,'disk or lock')
    root,report=path(scope)
    report.mkdir(parents=True,exist_ok=True)
    p=BASE/'protocol.json'
    if not p.exists():save(p,PROTOCOL)
    require(load(p)==PROTOCOL,'protocol change')
    stamp=gate()
    require(stamp==load(OUT/'full/verified.json')['signature'],'backtest drift')
    return root,report,fingerprint([stamp,PROTOCOL,scope,sha(Path(__file__))])

def finish(root,stage,t,extra=None):
    j=dict(seconds=time.monotonic()-t,peak_mib=psutil.Process().memory_info().peak_wset/2**20,extra=extra)
    save(root/(stage+'.json'),j)
    print(stage,j,flush=True)

def valid(p,sig):
    cp=p.with_suffix('.json')
    if not cp.exists():return False
    j=load(cp)
    require(j['signature']==sig and p.exists() and j['sha']==sha(p),'checkpoint drift '+str(p))
    return True

def commit(p,f,sig):
    parquet(f,p)
    save(p.with_suffix('.json'),dict(signature=sig,sha=sha(p),rows=len(f)))

def regime(ret,risk,liquid):
    return np.where(ret>.02,1,np.where(ret<-.02,-1,0)),risk>=.01,liquid

@lru_cache(1)
def tape_list():
    a=numba.typed.List()
    for x in tapes():a.append(x)
    return a

def launch(fn):
    import argparse
    from threadpoolctl import threadpool_limits
    a=argparse.ArgumentParser()
    a.add_argument('--scope',choices=['full','pilot'],required=True)
    with threadpool_limits(1):fn(a.parse_args().scope)

