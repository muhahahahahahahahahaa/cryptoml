from backtesting.config import (Risk,START,LOCK,M,DAY,SPOT,OUT,atomic,save,load,sha,require,fingerprint,parquet,progress,asdict)
from backtesting.engine import filters,gate
from backtesting.markets import N
from pathlib import Path
import numpy as np
import pandas as pd
import time,sys,shutil,json,psutil
from functools import lru_cache
V=OUT.parent/'retraining_v2/full'
VR=Path('reports/retraining_v2/full')
ROOT=OUT.parent/'exit_research_v1'
REPORT=Path('reports/exit_research_v1')
COMMON=1654041600000
FIRST=(COMMON-START)//M
ENTRIES={'E1':('M0','A'),'E2':('M3','fixed05'),'E3':('M3','top05'),'E4':('M0','fixed05')}
def csv(f,p):
    atomic(p,lambda q:f.to_csv(q,index=False))
def verified_v2(model,policy):
    d=V/'runs'/f'{model}_{policy}_1_1'
    files=[d/(k+'.parquet') for k in ['ledger','daily','rejected']]
    require([sha(p) for p in files]==load(d/'complete.json')['hashes'],'V2 ledger')
    return [pd.read_parquet(p) for p in files]
def source():
    require(shutil.disk_usage(OUT).free>10*2**30 and LOCK==1764547200000,'lock or disk')
    j=load(V/'published.json')
    for name,h in j['reports'].items():require(sha(VR/name)==h,'report '+name)
    for name,h in j['scores'].items():
        if 'logistic' in name:require(sha(V/name)==h,'scores')
    return fingerprint([sha(V/'published.json'),sha(V/'protocol.json'),sha(V/'daily.parquet'),sha(V/'loss.parquet'),
        sha(Path('ml/retraining/portfolio.py')),sha(Path('strategy_validation/sim.py')),sha(Path(__file__)),sha(Path(__file__).with_name('audit.py'))])
def bootstrap(x,b):
    n=len(x)
    gen=np.random.default_rng(9300)
    q,t=divmod(n,b)
    starts=gen.integers(n,size=(10000,q+1))
    z=np.r_[x,x[:b]]
    sums=np.convolve(z,np.ones(b),'valid')[:n]
    vals=sums[starts[:,:q]].sum(1)
    for i in range(t):vals+=z[starts[:,-1]+i]
    vals/=n
    return *np.percentile(vals,[2.5,97.5]),(1+np.count_nonzero(vals>=2*x.mean()))/10001

