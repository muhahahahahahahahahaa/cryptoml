"""Recover V2's prior-only logistic map, then validate against frozen scores."""
from ml.retraining.train import (ROOT,DATA,CLASSES,SPOT,PROBS,load,save,sha,fingerprint,require,
    frozen,calendar,probabilities,check,refs,joblib,np,pd,time,Path)
from ml.retraining.score import archive,targets,joined,prediction
from ml.calibration.core import forecast,execution,thresholds
from scipy.special import softmax
from .features import transform,COLUMNS
from sklearn.linear_model import LogisticRegression
V=ROOT/'full'
FOLD='2025-06'
CUT=1748736000000
DEV=1764547200000
OUTPUT=DATA.parents[0]/'live/checkpoints'
TARGET='Original Spot Long only: SL 1.5 ATR, TP 2R, 240 minutes'
def code():
    files=[Path(__file__),Path(__file__).with_name('features.py'),Path('ml/feature_registry.py'),Path('ml/schema.json'),Path('ml/calibration/core.py')]
    files+=sorted(Path('analysis').glob('*.py'))
    return fingerprint([sha(p) for p in files])
def model(k):
    require(k in ('M0','M3'),'registry')
    d=V/k/FOLD
    j=load(d/'manifest.json')
    require(j['model']==k and j['start']==CUT and j['max_train_end']<CUT and j['end']==DEV and tuple(j['classes'])==CLASSES and j['preprocessing']=='native NaN, unscaled','identity')
    for name in ['features.json']+(['model.joblib'] if k=='M3' else []):
        require(sha(d/name)==j['files'][name],'hash')
    cols=load(d/'features.json')
    check(cols)
    require(len(cols)==j['features'] and set(cols)<=set(COLUMNS),'features')
    if k=='M0':
        bundle,files=frozen(FOLD)
        require(bundle['features']==cols,'reference selection')
        m=bundle['model'];digest=sha(files['models'])
    else:
        m=joblib.load(d/'model.joblib');digest=sha(d/'model.joblib')
    require(list(m.classes_)==[0,1,2] and len(m.feature_names_)==len(cols),'class mapping')
    return m,dict(model=k,version=digest,columns=cols,cutoff=j['max_train_end'],classes=CLASSES,fold=FOLD,
        manifest=sha(d/'manifest.json'),preprocessing=j['preprocessing'],barrier=TARGET,status='SHADOW_ONLY')
def calibrate(k):
    h=[]
    if k=='M0':
        tar=targets('spot_long',False)
        for fold in list(calendar('spot'))[:2]:
            h.append(archive(joined(prediction('primary','spot_long','catboost',fold,False)[0],tar)))
        del tar
    for d in sorted((V/k).glob('20??-??')):
        if d.name>=FOLD:continue
        path=d/'predictions.parquet'
        j=load(d/'manifest.json')
        require(j['end']<=CUT and j['files'][path.name]==sha(path),'earlier OOF')
        f=pd.read_parquet(path)
        g=f.resolved if k=='M3' else f.resolved&f.original_oof
        h.append(archive(f[g]))
    a=pd.concat(h,ignore_index=True)
    require(a.label_end_time.max()<CUT and set(a.y)=={0,1,2},'calibration cutoff')
    p=a[PROBS].to_numpy()
    x=np.log(np.maximum(p,1e-12))
    lr=LogisticRegression(max_iter=400).fit(x,a.y.to_numpy())
    q=lr.predict_proba(x)
    payoff=execution(a,np.ones(1),1,True)[0][0]
    risk=a.risk.to_numpy()
    ev=forecast(q,risk[:,None]*payoff,0,risk,1)
    return dict(coef=lr.coef_.tolist(),intercept=lr.intercept_.tolist(),payoff=payoff.tolist(),
        threshold=float(thresholds(ev['expected_net_r'],q[:,0])[3]),prior_rows=len(a),calibration_end=int(a.label_end_time.max()))
def forward(m,j,x,risk):
    require(x.shape[1]==len(j['columns']) and not np.isinf(x).any() and np.isfinite(x).any(1).all(),'inputs')
    raw=probabilities(m,x)
    q=softmax(np.log(np.maximum(raw,1e-12))@np.asarray(j['coef']).T+j['intercept'],axis=1)
    return raw,q,forecast(q,risk[:,None]*np.asarray(j['payoff']),0,risk,1)
def prepare():
    from threadpoolctl import threadpool_limits
    pub=load(V/'published.json')
    result={}
    for k in ['M0','M3']:
        print('checking',k,flush=True)
        m,j=model(k)
        with threadpool_limits(1):j.update(calibrate(k))
        file=V/'scores'/k/'logistic'/(FOLD+'.parquet')
        require(sha(file)==pub['scores'][str(file.relative_to(V))],'score hash')
        ref=pd.read_parquet(file,columns=['asset','decision_time','score','risk','cut','valid',*PROBS])
        require(ref.decision_time.max()<DEV,'lock')
        raw=pd.read_parquet(V/k/FOLD/'predictions.parquet',columns=['asset','decision_time',*PROBS])
        error=0.;rows=0
        for r in refs('spot_long'):
            s=r['symbol'];asset=SPOT.index(s)
            sample=ref[(ref.asset==asset)&ref.valid].iloc[::200]
            times=pd.read_parquet(DATA/r['targets'],columns=['decision_time']).decision_time.to_numpy()
            require(times.max()<DEV,'development clock')
            idx=times.searchsorted(sample.decision_time)
            np.testing.assert_array_equal(times[idx],sample.decision_time)
            x=pd.read_parquet(DATA/r['features'],columns=j['columns']).iloc[idx].to_numpy(np.float32)
            p,q,out=forward(m,j,np.ascontiguousarray(x),sample.risk.to_numpy())
            old=raw[raw.asset==asset].set_index('decision_time').loc[sample.decision_time,PROBS]
            np.testing.assert_allclose(p,old,atol=1e-7)
            np.testing.assert_allclose(q,sample[PROBS],atol=1e-6)
            np.testing.assert_allclose(j['threshold'],sample.cut,atol=1e-6)
            np.testing.assert_allclose(out['expected_net_r'],sample.score,atol=1e-6)
            error=max(error,np.max(abs(out['expected_net_r']-sample.score)))
            rows+=len(sample)
        j.update(checked_rows=rows,max_ev_error=float(error))
        print(k,rows,error,j['threshold'],flush=True)
        result[k]=j
    save(OUTPUT/'models.json',dict(code=code(),models=result))

def registry():
    f=load(OUTPUT/'models.json')
    parity=load(OUTPUT/'parity.json')
    require(parity['code']==f['code']==code() and parity['columns']==266 and parity['rows']>0,'parity required')
    result={}
    for k,j in f['models'].items():
        m,actual=model(k)
        require(j['version']==actual['version'] and j['manifest']==actual['manifest'] and j['columns']==actual['columns'] and j['calibration_end']<CUT,'stale')
        result[k]=(m,j)
    require(set(result)=={'M0','M3'},'registry')
    return result
def infer(pair,frame):
    m,j=pair;t=time.perf_counter()
    x=transform(frame.tail(1))
    risk=1.5*x.atr_14.to_numpy()
    require(.0001<=risk[0]<.5,'risk')
    p,q,out=forward(m,j,x[j['columns']].to_numpy(np.float32,na_value=np.nan),risk)
    return dict(model=j['model'],version=j['version'],cutoff=j['cutoff'],risk=float(risk[0]),barrier=TARGET,
        raw=p[0].tolist(),calibrated=q[0].tolist(),classes=list(CLASSES),shadow=True,
        duration_ms=(time.perf_counter()-t)*1000,**{a:float(v[0]) for a,v in out.items()})
if __name__=='__main__':prepare()
