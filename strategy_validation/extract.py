from .common import *
from ml.calibration.engine import targets,joined,prediction,stream_jobs,compute,SIG
from ml.training.experiment_registry import refs
from ml.training.checkpoint import paths
from ml.training.prediction_store import probabilities
from ml.training.config import CLASSES,PROBS,DATA
from scipy.stats import ks_2samp,wasserstein_distance
import joblib

FOCUS='tf4h_volume_ratio tf4h_atr_percent historical_volatility_20 atr_14 tf4h_rsi_14 ema_200 funding_age_minutes'.split()

def drift(a,b):
    x=a[np.isfinite(a)]
    y=b[np.isfinite(b)]
    r=dict(n_ref=len(a),n=len(b),missing_ref=1-len(x)/max(len(a),1),missing=1-len(y)/max(len(b),1))
    if not len(x) or not len(y):return r
    bins=np.unique(np.quantile(x,np.arange(1,10)/10))
    def weights(z):
        h=np.bincount(np.searchsorted(bins,z,side='left'),minlength=len(bins)+1)+.5
        return h/h.sum()
    p,q=weights(x),weights(y)
    w=wasserstein_distance(x,y)
    r.update(psi=np.sum((p-q)*np.log(p/q)),ks=ks_2samp(x,y,method='asymp').statistic,
             wasserstein=w,standardized=w/x.std() if x.std() else np.nan)
    for label,z in [('ref',x),('now',y)]:
        for k,val in zip((5,50,95),np.percentile(z,[5,50,95])):r[label+str(k)]=val
    return r

def infer(v,m,fold,scope):
    name,_,start,end=fold
    files=paths(f'primary/{v}/{name}/{m}')
    cp=load(files['checkpoints'])
    require(cp['signature']==SIG and all(cp['files'][k]==sha(files[k]) for k in ['models','feature_importance']),'model fingerprint')
    bundle=joblib.load(files['models'])
    require(tuple(bundle['classes'])==CLASSES and bundle['signature']==SIG,'classes')
    cols=list(bundle['features'])
    imp=pd.read_parquet(files['feature_importance']).set_index('feature').importance
    frames=[];prev=[];now=[]
    for ref in refs(v):
        s=ref['symbol']
        if scope=='pilot' and s!='BTCUSDT':continue
        t=pd.read_parquet(DATA/ref['targets'],columns=['decision_time']).decision_time.to_numpy()
        require(t.max()<LOCK and (np.diff(t)>0).all(),'time')
        lo,hi=t.searchsorted([start,end])
        if hi<=lo:continue
        names=list(dict.fromkeys(cols+[k for k in FOCUS if k in ref['columns']]))
        x=pd.read_parquet(DATA/ref['features'],columns=names)
        def sample(left,right):
            return x.iloc[np.linspace(left,right-1,min(384,right-left),dtype=int)]
        prev.append(sample(t.searchsorted(start-180*DAY),lo))
        now.append(sample(lo,hi))
        x=x.iloc[lo:hi]
        vals=np.ascontiguousarray(x[cols].to_numpy(np.float32))
        p=probabilities(bundle['model'],vals)
        f=pd.DataFrame(p,columns=PROBS)
        f['missing_fraction']=np.isnan(vals).mean(1)
        f['valid_features']=np.isfinite(vals).any(1)&~np.isinf(vals).any(1)
        f['decision_time']=t[lo:hi]
        f['asset']=(FUT.index(s)+7 if v.startswith('futures') else SPOT.index(s))
        f['symbol']=s
        f['risk']=1.5*x.atr_14.to_numpy()
        f['volatility']=x.historical_volatility_20.to_numpy()
        frames.append(f)
    a,b=pd.concat(prev),pd.concat(now)
    diags=[dict(variant=v,model=m,fold=name,feature=k,selected=k in cols,importance=imp.get(k,np.nan),
                **drift(a[k].to_numpy(),b[k].to_numpy())) for k in b]
    return pd.concat(frames,ignore_index=True),pd.DataFrame(diags)

def extract(scope):
    t0=time.monotonic()
    root,report,sig=init(scope)
    sig=fingerprint([sig,source_check(),sha(Path(__file__))])
    jobs=stream_jobs(False)
    idx=0
    features=[]
    for plan in 'ACD':
        v,m,_=PLANS[plan]
        tar=targets(v,False)
        hist=[]
        for fold in jobs['primary',v,m]:
            name,_,start,end=fold
            src,digest=prediction('primary',v,m,fold,False)
            old=joined(src,tar)
            if hist:
                cp=load(CAL/v/m/(name+'.json'))
                original=OUT/'scores'/v/m/(name+'.parquet')
                dest=root/'predictions'/plan/(name+'.parquet')
                aux=root/'drift'/plan/(name+'.parquet')
                sign=fingerprint([sig,digest,sha(original),cp,sha(paths(f'primary/{v}/{name}/{m}')['models'])])
                if not (valid(dest,sign) and valid(aux,sign)):
                    f,diags=infer(v,m,fold,scope)
                    h=pd.concat(hist,ignore_index=True)
                    require(h.label_end_time.max()==cp['max_train_end']<start and end<=LOCK,'fit')
                    out,cuts=compute(f,h,v,cp['winner'])
                    np.testing.assert_allclose(cuts['logistic'],cp['cuts']['logistic'],atol=1e-6)
                    keep=['decision_time','asset','risk','valid_features','missing_fraction','volatility',
                          'expected_funding','data_quality_valid','raw_expected_net_r','logistic_prediction_entropy']
                    keep.extend(prefix+'_'+k for prefix in ('raw','logistic') for k in PROBS)
                    keep.extend('logistic_expected_'+k for k in ['gross_return','net_return','net_r'])
                    detail=out[keep].copy()
                    detail['fold']=name
                    detail['top1']=cp['cuts']['logistic'][3]
                    detail['fit_end']=cp['max_train_end']
                    original_rows=pd.read_parquet(original)
                    if scope=='pilot':original_rows=original_rows[original_rows.asset%7==0]
                    keys=['asset','decision_time']
                    scored=detail[detail.data_quality_valid].merge(original_rows[keys+['logistic']],on=keys,validate='1:1')
                    require(len(scored)==len(original_rows)==detail.data_quality_valid.sum(),'missing score')
                    np.testing.assert_allclose(scored.logistic,scored.logistic_expected_net_r,atol=2e-6)
                    # Outcomes only for diagnostics after all estimates have been frozen.
                    label=old[['decision_time','symbol','net_return','net_r_multiple','label_end_time','y']].copy()
                    label['asset']=label.pop('symbol').map({s:i+(7 if v.startswith('futures') else 0) for i,s in enumerate(FUT if v.startswith('futures') else SPOT)})
                    detail=detail.merge(label,on=keys,how='left',validate='1:1')
                    commit(aux,diags,sign)
                    commit(dest,detail,sign)
                features.append(pd.read_parquet(aux))
                idx+=1;progress(idx,29,t0)
            a=old[np.isfinite(old.risk)&(old.risk>=.0001)&(old.risk<.5)]
            hist.append(a.iloc[np.linspace(0,len(a)-1,min(4096,len(a)),dtype=int)].copy())
        del tar
    d=pd.concat(features,ignore_index=True)
    d['prior_importance']=d.groupby(['model','feature']).importance.shift()
    d['importance_change']=d.importance-d.prior_importance
    csv(d,report/'feature_drift.csv')
    finish(root,'extract',t0,sig)
if __name__=='__main__':launch(extract)

