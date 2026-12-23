"""Independent bounded verification of stored estimates and signed accounting."""
import argparse
import time
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from .core import METHODS, PROBS, validate, costs, require, CFG
from .engine import stream_jobs, ROOT, REPORT, checked, load, atomic, prediction


def audit_batch(f, side, stop):
    require(f.decision_time.lt(stop).all() and f.label_end_time.lt(stop).all()
            and (f.signal_time+1==f.decision_time).all(),'time')
    valid=f.data_quality_valid.to_numpy()
    pay=f[['expected_tp_return','expected_sl_return','expected_timeout_return']].to_numpy()
    for method in METHODS:
        q=f[[method+'_'+k for k in PROBS]].to_numpy()
        validate(q)
        gross=np.einsum('ij,ij->i',q,pay)
        fee=sum(costs(gross,side))
        net=gross-fee-f.expected_funding.to_numpy()
        require(np.isfinite(net[valid]).all(),'nonfinite EV')
        for name,value in [('gross_return',gross),('net_return',net),('net_r',net/f.risk.to_numpy())]:
            np.testing.assert_allclose(f[method+'_expected_'+name].to_numpy()[valid],value[valid],
                                       rtol=1e-9,atol=1e-12)
        action=np.where(valid&(net>0),'LONG' if side==1 else 'SHORT','NO_TRADE')
        require((f[method+'_research_decision']==action).all(),'decision')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--scope',choices=['pilot','full'],required=True)
    parser.add_argument('--batch',type=int,default=32768)
    parser.add_argument('--follow',action='store_true')
    args=parser.parse_args()
    pilot=args.scope=='pilot'
    rows=[]
    started=time.monotonic()
    for (exp,v,model),folds in stream_jobs(pilot).items():
        for fold in folds[1:]:
            name,_,start,end=fold
            path=ROOT/args.scope/exp/v/model/(name+'.parquet')
            deadline=time.monotonic()+600
            while args.follow and not path.with_suffix('.json').is_file():
                require(time.monotonic()<deadline,'writer timeout')
                time.sleep(3)
            cp=checked(path,load(path.with_suffix('.json'))['signature'])
            require(cp['max_train_end']<start and cp['max_eval_end']<end<=CFG.lock,'lock')
            src,_=prediction(exp,v,model,fold,pilot)
            n=0
            for batch in pq.ParquetFile(path).iter_batches(batch_size=args.batch,use_threads=False):
                f=batch.to_pandas()
                a=src.iloc[n:n+len(f)]
                for k in ['symbol','decision_time','label_end_time']:
                    require(np.array_equal(f[k],a[k]),'order')
                require(np.array_equal(f[['raw_'+k for k in PROBS]],a[list(PROBS)]),'probability drift')
                audit_batch(f,1 if v.endswith('long') else -1,end)
                n+=len(f)
            require(n==len(src)==cp['rows'],'missing predictions')
            rows.append(dict(experiment=exp,variant=v,model=model,fold=name,rows=n,passed=True))
            print(len(rows),v,model,name,round(time.monotonic()-started,1),flush=True)
    atomic(REPORT/args.scope/'artifact_validation.csv',lambda q:pd.DataFrame(rows).to_csv(q,index=False))


if __name__=='__main__':
    main()
