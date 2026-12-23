"""One chronological stream per experiment, variant and model."""
import argparse
import time
import os
import shutil
import json
from pathlib import Path
from ml.training.config import BASE, DATA, PRIMARY, CFG, CLASSES, load, plans, sha, fingerprint, require
from ml.training.experiment_registry import verify_sources, refs
from ml.training.prediction_store import check_oof
from threadpoolctl import threadpool_limits
import numpy as np
import pandas as pd
import pyarrow as pa
import psutil
from .core import (C, PROBS, RULE_NAMES, METHODS, earlier, fit, execution, forecast, thresholds)

ROOT = DATA/'experiments/calibration_v1'
REPORT = DATA.parents[1]/'reports/calibration'
SIG = 'fc3c1b7de92e544829ea98f6c2b55b4ac99f807e294418d0fdb5a5adb3624e24'


def atomic(path,write):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_suffix(path.suffix+'.tmp')
    try:
        write(tmp)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def save(path,obj):
    atomic(path,lambda p:p.write_text(json.dumps(obj,allow_nan=False),encoding='utf8'))


def source_check():
    m = load(BASE/'manifests'/(SIG+'.json'))
    require(m['lock']==CFG.lock==1764547200000 and tuple(m['classes'])==CLASSES and
            m['barrier']==PRIMARY==C.name and (C.stop_factor,C.target_factor,C.bars)==(1.5,2.,16),'manifest')
    require(verify_sources()==m['source'],'source drift')
    return fingerprint([sha(BASE/'manifests'/(SIG+'.json')),sha(Path(__file__)),
                        sha(Path(__file__).with_name('core.py')),repr(C),RULE_NAMES])


def stream_jobs(pilot):
    from collections import defaultdict
    jobs = defaultdict(list)
    for exp,v,f,names in plans():
        if exp=='weighted': continue
        for name in names:
            if name!='dummy':
                jobs[exp,v,name].append(f)
    return jobs


def targets(v,pilot):
    blocks=[]
    for ref in refs(v):
        if pilot and ref['symbol']!='BTCUSDT': continue
        path=DATA/ref['targets']
        y=pd.read_parquet(path,columns='candidate_id decision_time label_end_time primary gross_return net_return net_r_multiple holding_minutes mfe_percent mae_percent timeframe'.split())
        require(y.timeframe.eq('15m').all() and y.decision_time.lt(CFG.lock).all() and
                y.label_end_time.dropna().lt(CFG.lock).all(),'lock')
        atr=pd.read_parquet(DATA/ref['features'],columns=['atr_14']).atr_14
        y['risk']=atr.iloc[:len(y)].to_numpy()*C.stop_factor
        rules=pd.read_parquet(path.with_name('strategy_refs.parquet'),columns=['outcome_row','strategy_id','decision_time'])
        idx=rules.outcome_row.to_numpy(int)
        require(np.array_equal(y.decision_time.to_numpy()[idx],rules.decision_time),'strategy clock')
        bits=np.zeros(len(y),np.uint16)
        np.bitwise_or.at(bits,idx,np.array([1<<RULE_NAMES.index(x) for x in rules.strategy_id],np.uint16))
        y['strategies']=bits
        blocks.append(y.drop(columns='timeframe'))
    return pd.concat(blocks,ignore_index=True).set_index('candidate_id',verify_integrity=True)


def prediction(exp,v,model,fold,pilot):
    key=Path(exp,v,fold[0],model)
    src=(BASE/'predictions'/key).with_suffix('.parquet')
    cp=load((BASE/'checkpoints'/key).with_suffix('.json'))
    digest=sha(src)
    require(cp['signature']==SIG and cp['files']['predictions']==digest,'prediction drift')
    f=pd.read_parquet(src)
    check_oof(f,fold)
    for col,val in zip(('experiment_id','variant','fold_id','model_name','market','direction'),
                       (exp,v,fold[0],model,v.split('_')[0],v.split('_')[-1])):
        require(f[col].eq(val).all(),col)
    if pilot: f=f[f.symbol=='BTCUSDT']
    require(len(f)>0 and not f.duplicated(['symbol','decision_time']).any(),'missing/duplicate')
    return f.reset_index(drop=True),digest


def joined(f,t):
    a=t.reindex(f.sample_id).reset_index(drop=True)
    for k,l in [('decision_time','decision_time'),('label_end_time','label_end_time'),('actual_class','primary')]:
        require(np.array_equal(f[k],a.pop(l)), 'missing/mismatched '+l)
    a['y']=pd.Categorical(f.actual_class,categories=CLASSES).codes
    return pd.concat([f[['symbol','decision_time','label_end_time',*PROBS]],a],axis=1)


def compute(f,h,v,winner):
    x=f[list(PROBS)].to_numpy()
    p=h[list(PROBS)].to_numpy()
    y=h.y.to_numpy()
    side=1 if v.endswith('long') else -1
    spot=v.startswith('spot')
    risk=f.risk.to_numpy()
    valid=np.isfinite(risk)&(risk>=C.min_distance)&(risk<.5)
    pay,fund=execution(h,risk,side,spot)
    histpay,_=execution(h,h.risk.to_numpy(),side,spot)
    result=dict(signal_time=f.decision_time-1,data_quality_valid=valid,expected_funding=fund,
                risk_reward_ratio=C.target_factor,expected_tp_return=pay[:,0],
                expected_sl_return=pay[:,1],expected_timeout_return=pay[:,2],selected_method=winner)
    cuts={}
    for method,transform in zip(METHODS,fit(p,y)):
        q=transform(x)
        old=transform(p)
        past=forecast(old,histpay,fund,h.risk.to_numpy(),side)
        cuts[method]=thresholds(past['expected_net_r'],old[:,0])
        out=forecast(q,pay,fund,risk,side)
        if method!='raw': out.update(zip(PROBS,q.T))
        out['research_decision']=np.where(valid & (out['expected_net_return']>0),
                                          'LONG' if side==1 else 'SHORT','NO_TRADE')
        out['rejection_reason']=np.where(~valid,'risk',np.where(out['expected_net_return']>0,'','nonpositive'))
        result.update({method+'_'+k:a for k,a in out.items()})
    base=f.rename(columns={k:'raw_'+k for k in PROBS})
    return pd.concat([base,pd.DataFrame(result,index=f.index)],axis=1), cuts


def checked(path,signature):
    cp=path.with_suffix('.json')
    if not cp.exists(): return None
    j=load(cp)
    require(j['signature']==signature and path.exists() and sha(path)==j['sha'],'stale checkpoint '+str(path))
    return j


def run(args):
    root=ROOT/args.scope
    pilot=args.scope=='pilot'
    jobs=stream_jobs(pilot)
    start=time.monotonic()
    require(shutil.disk_usage(DATA).free>15*1024**3,'disk')
    sig=source_check()
    total=sum(len(fs) for fs in jobs.values())
    done=0
    last=None
    for (exp,v,model),folds in jobs.items():
        if last!=v:
            t=targets(v,pilot)
            last=v
        hist=[]
        losses=dict.fromkeys(METHODS,0.)
        digest=sig
        for fold in folds:
            tick=time.monotonic()
            src,d=prediction(exp,v,model,fold,pilot)
            digest=fingerprint([digest,d,args.scope,fold,model,exp,v])
            f=joined(src,t)
            path=root/exp/v/model/(fold[0]+'.parquet')
            done+=1
            if hist:
                h=earlier(pd.concat(hist,ignore_index=True),fold[2])
                require(len(h)>0 and h.label_end_time.max()<fold[2], 'purge')
                j=checked(path,digest) if args.action!='run' else None
                if j is None:
                    require(args.action!='verify','missing checkpoint')
                    out,cuts=compute(f,h,v,min(losses,key=losses.get))
                    for k,val in zip(('market','direction','variant','fold_id','model_name','experiment_id'),
                                     (v.split('_')[0],v.split('_')[-1],v,fold[0],model,exp)):
                        out[k]=val
                    ll={m:float(-np.log(np.maximum(out[[m+'_'+k for k in PROBS]].to_numpy()[np.arange(len(f)),f.y],1e-15)).mean()) for m in METHODS}
                    atomic(path,lambda p:out.to_parquet(p,compression='zstd',index=False,row_group_size=32768))
                    j=dict(signature=digest,sha=sha(path),cuts=cuts,losses=ll,rows=len(f),
                           train_rows=len(h),max_train_end=int(h.label_end_time.max()),validation_start=fold[2],
                           max_eval_end=int(f.label_end_time.max()),winner=min(losses,key=losses.get),
                           seconds=time.monotonic()-tick,peak_mb=psutil.Process().memory_info().peak_wset/2**20,
                           bytes=path.stat().st_size)
                    save(path.with_suffix('.json'),j)
                    del out
                require(j['max_train_end']<fold[2] and j['max_eval_end']<CFG.lock and
                        j['rows']==len(f) and j['winner']==min(losses,key=losses.get),'audit')
                for m in METHODS: losses[m]+=j['losses'][m]
            # Deterministic bounded archive, equal maximum contribution per fold.
            sample=f[np.isfinite(f.risk)&(f.risk>=C.min_distance)&(f.risk<.5)]
            hist.append(sample.iloc[np.linspace(0,len(sample)-1,min(4096,len(sample)),dtype=int)].copy())
            elapsed=time.monotonic()-start
            print(f'{done}/{total} {exp} {v} {model} {fold[0]} {elapsed:.1f}s ETA {elapsed*(total/done-1):.1f}s',flush=True)
    print('Complete',elapsed,psutil.Process().memory_info().peak_wset/2**20)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['run','resume','verify','reports'])
    parser.add_argument('--scope',choices=['pilot','full'],required=True)
    parser.add_argument('--workers',type=int,choices=range(1,5),default=2)
    parser.add_argument('--thresholds',type=float,nargs='+',default=[.05,.1,.2])
    args=parser.parse_args()
    pa.set_cpu_count(args.workers)
    with threadpool_limits(args.workers):
        if args.action=='reports':
            from .reports import report
            report(args)
        else: run(args)

