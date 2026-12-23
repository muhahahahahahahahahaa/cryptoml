"""Local CPU walk-forward experiments. Never read raw market archives."""
from ml.training.config import DATA,CFG,SEED,CLASSES,PROBS,sha,load,require,fingerprint,calendar,PRIMARY
from ml.training.experiment_registry import refs,identity
from ml.training.checkpoint import paths
from ml.training.prediction_store import probabilities,validate
from ml.calibration.engine import atomic,save,SIG,source_check
from ml.models.catboost_model import create
from ml.walk_forward import split
from ml.feature_registry import check
from ml.feature_selection import select
from ml.sample_weights import uniqueness
from ml.config import ms
from pathlib import Path
import numpy as np
import pandas as pd
import joblib,psutil,time,shutil,threading,os,sys
from catboost import CatBoostRegressor

ROOT=DATA/'experiments/retraining_v2'
REPORT=Path('reports/retraining_v2')
SPOT='BTCUSDT ETHUSDT DOGEUSDT SHIBUSDT BNBUSDT XRPUSDT SOLUSDT'.split()
MODELS={'M0':0,'M1':12,'M2':24,'M3':36,'M4':0,'R24':24,'N24':24}
COMMON=ms('2022-06-01')
DAY=86400000
PLAN=dict(models=MODELS,common=COMMON,lock=CFG.lock,half_life_days=365.25,seed=SEED,
          policies=['A','B','fixed05','top05','top1','positive30','floor90','NO_TRADE'],
          primary='paired logistic log loss vs M0, 7 and 28 day circular blocks, familywise Bonferroni',
          exploratory='All trading, regression and secondary predictive metrics. No winner selection.',
          stress=['base','cost1.5','cost2','delay2','delay5'],iterations=300)
def pq(f,p):
    atomic(p,lambda t:f.to_parquet(t,index=False,compression='zstd'))
def csv(f,p):
    atomic(p,lambda t:f.to_csv(t,index=False))
def window(model,fold):
    name,left,start,end=fold
    require(left<start<end<=CFG.lock,'holdout')
    n=MODELS[model]
    if n:
        left=ms(pd.Timestamp(start,unit='ms')-pd.DateOffset(months=n))
        require(left>=ms(CFG.start),'insufficient history')
    return name,left,start,end
def decay(t,start):
    w=np.exp2((t.astype(float)-start)/(365.25*DAY))
    return w/w.mean()
def jobs(scope):
    folds=[f for f in calendar('spot') if f[0]>='2020-12']
    if scope=='pilot':
        return [('M2',window('M2',f)) for f in folds[:2]]
    return [(k,window(k,f)) for k in MODELS for f in folds]
def frozen(name):
    files=paths('primary/spot_long/'+name+'/catboost')
    cp=load(files['checkpoints'])
    require(cp['signature']==SIG and all(sha(files[k])==v for k,v in cp['files'].items()),'baseline changed')
    b=joblib.load(files['models'])
    require(tuple(b['classes'])==CLASSES and b['signature']==SIG,'class order')
    return b,files
def target(model):
    return {'R24':'net_r_multiple','N24':'net_return'}.get(model,'primary')
def subset(x,idx):
    return x.iloc[idx].to_numpy(dtype=np.float32,copy=True)
def verified(d,signature):
    if not (d/'manifest.json').exists():return False
    j=load(d/'manifest.json')
    require(j['signature']==signature and all((d/k).is_file() and sha(d/k)==v for k,v in j['files'].items()),'stale '+str(d))
    return True
def train(scope,k,fold,threads,stamp):
    t0=time.monotonic()
    name,left,start,end=fold
    d=ROOT/scope/k/name
    signature=fingerprint([stamp,scope,k,fold])
    if verified(d,signature):return
    require(shutil.disk_usage(DATA).free>10*2**30,'space')
    refset=[r for r in refs('spot_long') if scope=='full' or r['symbol']=='BTCUSDT']
    cols=refset[0]['columns']
    check(cols)
    parts=[];samples=[];metadata=[];us=[];counts={}
    for ref in refset:
        s=ref['symbol']
        require(ref['columns']==cols and ref['barrier_config_id']==PRIMARY,'schema')
        y=pd.read_parquet(DATA/ref['targets'],columns='candidate_id symbol decision_time entry_time label_end_time primary eligible net_return net_r_multiple gross_return timeframe'.split())
        times=y.decision_time.to_numpy()
        ends=y.label_end_time.to_numpy(dtype=float,na_value=np.nan)
        require(y.symbol.eq(s).all() and y.timeframe.eq('15m').all() and times.max()<CFG.lock and
                np.all(np.diff(times)>0) and np.nanmax(ends)<CFG.lock,'lock')
        tr,va,purged,_=split(times,ends,fold)
        if k in ['R24','N24']:tr &= np.isfinite(y[target(k)].to_numpy(float,na_value=np.nan))
        i=np.flatnonzero(tr);j=np.flatnonzero((times>=start)&(times<end))
        counts[s]=dict(train=len(i),clock=len(j),purged=int(purged.sum()))
        if not len(j) and not len(i):continue
        if len(i):
            a=y.iloc[i]
            require(a.eligible.all() and a.primary.isin(CLASSES).all() and (a.entry_time>=a.decision_time).all()
                    and (a.label_end_time>=a.entry_time).all() and a.label_end_time.max()<start,'purge')
            us.append(uniqueness(a.entry_time.to_numpy(np.int64),ends[i].astype(np.int64))[1])
            ix=i[np.linspace(0,len(i)-1,min(384,len(i)),dtype=int)]
            samples.append(pd.read_parquet(DATA/ref['features'],columns=cols).iloc[ix].copy())
            metadata.append(a[['decision_time','label_end_time','primary','net_return','net_r_multiple']])
        b=y.iloc[j].copy()
        b['resolved']=va[j]
        b['asset']=SPOT.index(s)
        parts.append((ref,i,j,b))
    meta=pd.concat(metadata,ignore_index=True)
    u=np.concatenate(us)
    require(np.isfinite(u).all() and (u>0).all(),'uniqueness')
    sample=pd.concat(samples,ignore_index=True).astype(float)
    if k=='M0':
        bundle,files=frozen(name)
        chosen=list(bundle['features'])
        model=bundle['model']
        require(int(load(files['metrics'])['max_train_end'])==int(meta.label_end_time.max()),'baseline clock')
    else:
        state=select(sample)[0]
        chosen=state.feature[state.selected].tolist()
        pq(state,d/'selection.parquet')
    check(chosen)
    X=None if k=='M0' else np.empty((len(meta),len(chosen)),np.float32)
    frames=[];vals=[];offset=0
    names=list(dict.fromkeys(chosen+['atr_14','tf4h_atr_percent','historical_volatility_20']))
    for ref,i,j,b in parts:
        x=pd.read_parquet(DATA/ref['features'],columns=names)
        if X is not None and len(i):X[offset:offset+len(i)]=x.iloc[i][chosen].to_numpy(np.float32)
        offset+=len(i)
        v=x.iloc[j]
        vals.append(v[chosen].to_numpy(np.float32))
        b['risk']=1.5*v.atr_14.to_numpy()
        b['atr4']=v.tf4h_atr_percent.to_numpy()
        b['vol']=v.historical_volatility_20.to_numpy()
        frames.append(b)
        del x
    out=pd.concat(frames,ignore_index=True)
    out['y']=pd.Categorical(out.primary,categories=CLASSES).codes
    V=np.ascontiguousarray(np.concatenate(vals))
    out['missing']=np.isnan(V).mean(1)
    out['valid']=np.isfinite(V).any(1)&~np.isinf(V).any(1)&out.risk.between(.0001,.5,inclusive='left')
    require(not out.duplicated(['decision_time','asset']).any() and len(out)==sum(a['clock'] for a in counts.values()),'alignment')
    reg=k in ['R24','N24']
    if X is not None:
        require(not np.isinf(X).any(),'infinite')
        model=create(SEED).set_params(thread_count=threads)
        labels=pd.Categorical(meta.primary,categories=CLASSES).codes.astype(int)
        if reg:
            params=model.get_params()
            params['loss_function']='RMSE'
            model=CatBoostRegressor(**params)
            labels=meta[target(k)].to_numpy(float)
        w=decay(meta.decision_time.to_numpy(),start) if k=='M4' else None
        print('fit',scope,k,name,X.shape,flush=True)
        model.fit(X,labels,sample_weight=w)
        del X
        atomic(d/'model.joblib',lambda p:joblib.dump(model,p,compress=2))
        model=joblib.load(d/'model.joblib')
    if reg:
        out['direct']=model.predict(V,thread_count=threads)
        require(np.isfinite(out.direct).all(),'prediction')
    else:
        out[PROBS]=probabilities(model,V)
        if k=='M0':
            old=pd.read_parquet(files['predictions']).set_index('sample_id')
            z=out[out.resolved].set_index('candidate_id')
            require(old.index.is_unique and z.index.is_unique and old.index.isin(z.index).all(),'baseline keys')
            extra=z[~z.index.isin(old.index)]
            require(all(counts[s]['train']==0 for s in extra.symbol.unique()),'unexpected missing OOF')
            if len(extra):print(name,'cold start rows',extra.symbol.value_counts().to_dict(),flush=True)
            out['original_oof']=out.candidate_id.isin(old.index)
            np.testing.assert_allclose(z.loc[old.index,PROBS],old[PROBS],atol=1e-6)
    out['fold']=name
    pq(out,d/'predictions.parquet')
    save(d/'features.json',chosen)
    stability=pd.DataFrame(dict(feature=chosen,missing_train=sample[chosen].isna().mean().values,
        missing_now=np.isnan(V).mean(0),importance=model.feature_importances_))
    pq(stability,d/'features.parquet')
    hashes={p.name:sha(p) for p in d.iterdir() if p.suffix in ('.parquet','.joblib','.json') and p.name!='manifest.json'}
    save(d/'manifest.json',dict(signature=signature,model=k,fold=name,left=left,start=start,end=end,
        n=len(meta),clock=len(out),symbols=counts,max_train_end=int(meta.label_end_time.max()),features=len(chosen),
        mean_uniqueness=float(u.mean()),weight='decay' if k=='M4' else 'uniform',preprocessing='native NaN, unscaled',
        target=target(k),mean_r=float(meta.net_r_multiple.mean()),mean_net=float(meta.net_return.mean()),
        params=model.get_params(),classes=CLASSES,files=hashes,seconds=time.monotonic()-t0,
        peak_mib=psutil.Process().memory_info().peak_wset/2**20))
    require(verified(d,signature),'commit')

def signature(source,threads):
    return fingerprint([source,PLAN,threads,sha(Path(__file__)),identity(source),sha(Path('ml/sample_weights.py'))])
def main(scope,threads):
    require(1<=threads<=8 and scope in ['pilot','full'],'settings')
    root=ROOT/scope
    start=time.monotonic()
    todo=jobs(scope)
    active=['verification']
    def monitor():
        proc=psutil.Process()
        while True:
            r=dict(stage=active[0],elapsed=time.monotonic()-start,ram_mib=proc.memory_info().rss/2**20,
                   peak_mib=proc.memory_info().peak_wset/2**20,free_gib=shutil.disk_usage(DATA).free/2**30)
            save(root/'status.json',r)
            time.sleep(20)
    require(shutil.disk_usage(DATA).free>10*2**30,'need 10 GiB')
    print('Free GiB',shutil.disk_usage(DATA).free/2**30,'estimate 3-8 GiB, 4-7 GiB RAM',flush=True)
    threading.Thread(target=monitor,daemon=True).start()
    stamp=signature(source_check(),threads)
    if scope=='full':
        require(load(ROOT/'pilot/trained.json')['signature']==stamp,'pilot')
    save(root/'protocol.json',dict(plan=PLAN,signature=stamp,threads=threads))
    for i,(k,fold) in enumerate(todo,1):
        active[0]=k+' '+fold[0]
        train(scope,k,fold,threads,stamp)
        elapsed=time.monotonic()-start
        print(active[0],f'{100*i/len(todo):.2f}% {elapsed:.1f}s ETA {elapsed*(len(todo)-i)/i:.1f}s',flush=True)
    save(root/'trained.json',dict(signature=stamp,seconds=time.monotonic()-start,models=len(todo)))
    active[0]='trained'
    print('verified training',scope,flush=True)
if __name__=='__main__':
    main(sys.argv[1],int(sys.argv[2]) if len(sys.argv)>2 else 4)

