"""Replay frozen outer models on all development clocks, including missing OOF outcomes."""
from .config import *
from ml.calibration.engine import targets,joined,prediction,stream_jobs,compute,SIG,source_check
from ml.training.experiment_registry import refs
from ml.training.checkpoint import paths
from ml.training.prediction_store import probabilities
from ml.training.config import CLASSES
from threadpoolctl import threadpool_limits
import joblib,psutil

def replay(v,m,fold,src):
    key=f'primary/{v}/{fold[0]}/{m}'
    files=paths(key)
    j=load(files['checkpoints'])
    require(j['signature']==SIG and sha(files['models'])==j['files']['models'],'model drift')
    bundle=joblib.load(files['models'])
    require(bundle['signature']==SIG and tuple(bundle['classes'])==CLASSES,'class mapping')
    model=bundle['model']
    cols=list(bundle['features'])
    frames=[]
    for r in refs(v):
        s=r['symbol']
        times=pd.read_parquet(DATA/r['targets'],columns=['decision_time']).decision_time.to_numpy()
        require((np.diff(times)>0).all() and times.max()<LOCK,'development calendar')
        lo,hi=times.searchsorted(fold[2:])
        if hi<=lo:continue
        # Features are the frozen development-only matrix, in decision clock order.
        x=pd.read_parquet(DATA/r['features'],columns=list(dict.fromkeys(cols+['atr_14','bb_lower','rsi_14'])))
        x=x.iloc[lo:hi]
        values=np.ascontiguousarray(x[cols].to_numpy(dtype=np.float32))
        p=probabilities(model,values)
        f=pd.DataFrame(p,columns=PROBS)
        f['risk']=x.atr_14.to_numpy()*1.5
        f['mean']=(x.bb_lower.to_numpy()>0)&(x.rsi_14.to_numpy()<=30)
        f['decision_time']=times[lo:hi]
        f['symbol']=s
        f['asset']=(SPOT.index(s) if v.startswith('spot') else FUT.index(s)+7)
        frames.append(f)
    f=pd.concat(frames,ignore_index=True)
    overlap=src.merge(f,on=['symbol','decision_time'],validate='1:1',suffixes=('','_replay'))
    require(len(overlap)==len(src),'clock mismatch')
    np.testing.assert_allclose(overlap[list(PROBS)],overlap[[k+'_replay' for k in PROBS]],atol=1e-6)
    return f

def run():
    t=time.monotonic()
    freeze=setup()
    sig=source_check()
    jobs=stream_jobs(False)
    pairs=list(dict.fromkeys((v,m) for v,m,_ in PLANS.values()))
    total=sum(len(jobs['primary',v,m])-1 for v,m in pairs)
    done=0
    audit=[]
    for v,m in pairs:
        tar=targets(v,False)
        hist=[]
        for fold in jobs['primary',v,m]:
            name,_,start,end=fold
            src,raw=prediction('primary',v,m,fold,False)
            old=joined(src,tar)
            if hist:
                dest=OUT/'scores'/v/m/(name+'.parquet')
                cp=dest.with_suffix('.json')
                ref=load(CAL/v/m/(name+'.json'))
                require(ref['max_train_end']<start and end<=LOCK,'leakage')
                signature=fingerprint([freeze,sig,raw,ref,sha(Path(__file__)),sha(paths(f'primary/{v}/{name}/{m}')['models'])])
                if not (cp.exists() and dest.exists() and load(cp)['source']==signature and sha(dest)==load(cp)['sha']):
                    f=replay(v,m,fold,src)
                    h=pd.concat(hist,ignore_index=True)
                    require(h.label_end_time.max()<start,'purge')
                    out,cuts=compute(f,h,v,ref['winner'])
                    result=f[['decision_time','asset','risk','mean']].copy()
                    for label,method in [('logistic','logistic'),('raw','raw'),('prior',ref['winner'])]:
                        np.testing.assert_allclose(cuts[method],ref['cuts'][method],atol=1e-6)
                        result[label]=out[method+'_expected_net_r']
                        result[label+'_top']=result[label]>=ref['cuts'][method][3]
                    valid=np.isfinite(f.risk)&f.risk.between(.0001,.5,inclusive='left')
                    result['fold']=int(name.replace('-',''))
                    parquet(result[valid],dest)
                    save(cp,dict(source=signature,sha=sha(dest),clock_rows=len(f),baseline=len(src),
                                 invalid_atr=int((~valid).sum()),v=v,m=m,fold=name,fit_end=ref['max_train_end'],start=start))
                audit.append(load(cp))
                done+=1
                progress(done,total,t)
            z=old[np.isfinite(old.risk)&(old.risk>=.0001)&(old.risk<.5)]
            hist.append(z.iloc[np.linspace(0,len(z)-1,min(4096,len(z)),dtype=int)].copy())
        del tar
    csv(pd.DataFrame(audit),'backtest_leakage_audit')
    print('peak',psutil.Process().memory_info().peak_wset)

if __name__=='__main__':
    with threadpool_limits(1):run()
