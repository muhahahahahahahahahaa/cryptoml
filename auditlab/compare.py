"""Compare shadow arrays only. No execution events or balances."""
from .replay import OUT,WINDOWS,CACHE,DATES,SYMS,DAY,pd,np,ms,json
from paperlab.state import HOME,PAIRS
from paperlab.paper import plan,threshold
from backtesting.engine import filters
def errors(ref,cold,atol=1e-11,rtol=1e-9):
    mask=np.isnan(ref)!=np.isnan(cold)
    delta=np.abs(ref-cold)
    rel=delta/np.maximum(np.abs(ref),1e-12)
    bad=~np.isclose(ref,cold,rtol=rtol,atol=atol,equal_nan=True)
    return mask,bad,np.nan_to_num(delta,nan=0),np.nan_to_num(rel,nan=0)
def score_cut(frames,k,j):
    if k=='M0':return np.full(len(frames[0]),j['threshold'])
    z=pd.concat([f[['t',k]] for f in frames]).dropna()
    hist=list(z.itertuples(index=False,name=None))
    t=frames[0].t.to_numpy();days=t//DAY*DAY
    cuts={d:threshold(hist,d)[0] for d in np.unique(days) if d>=t[0]+30*DAY}
    return np.array([cuts.get(d,np.nan) for d in days],float)
def geometry(f,s,policy):
    tick,step,qmin,vmin=filters()[SYMS.index(s)]
    rules=dict(tick=tick,step=step,min_qty=qmin,min_value=vmin,min_price=tick,max_price=np.inf,max_qty=np.inf,max_value=np.inf)
    a=dict(mode='baseline',policy=policy,equity=1000.,cash=1000.,positions={},drawdown=0.,halt=False,cooldown={})
    out=[]
    for t,price,opening,risk,v in f[['t','anchor','entry','risk','liquid']].itertuples(index=False,name=None):
        if not .0001<=risk<.5:out.append((-1,-1,0,'risk'));continue
        x,why=plan(None,a,s,dict(reference_price=price,atr=risk*price/1.5),dict(open=opening),rules,v,t+60000,t)
        out.append((x.get('stop_loss',-1),x.get('take_profit',-1),x.get('position_quantity',0),why))
    return np.array(out,dtype=object)
def compare():
    cfg=json.loads((HOME/'checkpoints/models.json').read_text())['models']
    fs=[];ps=[];ds=[];near=[]
    for date in DATES:
        def frames(w):return [pd.read_parquet(CACHE/(date+s+str(w)+'.parquet')) for s in SYMS]
        base=frames("stream")
        targets={m:score_cut(base,m,j) for m,j in cfg.items()}
        baseline={}
        for w in (0,*WINDOWS):
            test=frames(w) if w else base
            for m,j in cfg.items():
                cols=j['columns'];cuts=score_cut(test,m,j);ref=targets[m]
                for s,x,y in zip(SYMS,base,test):
                    np.testing.assert_array_equal(x.t,y.t)
                    key=dict(date=date,symbol=s,model=m,bars=w or 'full',rows=len(y),regime_sigma=float(x.historical_volatility_20.median()))
                    a,b,d,r=errors(x[cols].to_numpy(float),y[cols].to_numpy(float))
                    for i,col in enumerate(cols):
                        fs.append(dict(**key,feature=col,nan_diff=a[:,i].sum(),bad=b[:,i].sum(),initial_bad=int(b[0,i]),max_abs=d[:,i].max(),max_rel=r[:,i].max()))
                    probs=[]
                    for k in ['raw','cal']:
                        fields=[m+k+str(i) for i in range(3)]
                        probs.append(np.abs(x[fields].to_numpy()-y[fields].to_numpy()).max(axis=1))
                    ev=np.abs(x[m]-y[m]).to_numpy()
                    if np.any(np.isnan(x[m])!=np.isnan(y[m])):raise ValueError('eligibility mismatch')
                    ps.append(dict(**key,bad_features=b.any(axis=1).sum(),nan_diff=a.any(axis=1).sum(),initial_bad=int(b[0].sum()),max_abs=d.max(),max_rel=r.max(),max_raw=probs[0].max(),max_cal=probs[1].max(),max_ev=np.nanmax(ev),bad_ev=(ev>1e-9).sum(),bad_prob=(np.maximum(*probs)>1e-9).sum()))
                    known=np.isfinite(ref)&np.isfinite(cuts)
                    signal=x[m].to_numpy()>=ref;other=y[m].to_numpy()>=cuts
                    ix=np.flatnonzero(known)
                    for i in ix[np.argsort(abs(x[m].to_numpy()[ix]-ref[ix]))[:3]]:
                        near.append(dict(**key,t=x.t.iat[i],score=x[m].iat[i],cold_score=y[m].iat[i],cut=ref[i],cold_cut=cuts[i],distance=abs(x[m].iat[i]-ref[i]),agree=signal[i]==other[i]))
                    for entry,policy in PAIRS:
                        if (m=='M0')!=(entry=='E1'):continue
                        # identical ATR and decision price imply identical baseline planning inputs
                        if (s,policy) not in baseline:baseline[s,policy]=geometry(x,s,policy)
                        g=baseline[s,policy]
                        z=g if np.array_equal(x.risk,y.risk,equal_nan=True) else geometry(y,s,policy)
                        dd=(z!=g)
                        ds.append(dict(**key,entry=entry,policy=policy,eligible_cuts=known.sum(),no_cut=(~known).sum(),cut_mismatch=(~np.isclose(ref,cuts,equal_nan=True,atol=1e-9,rtol=0)).sum(),max_cut=np.nanmax(abs(ref-cuts)),signals=signal.sum(),entry_diff=(other!=signal).sum(),agreement=(signal[known]==other[known]).mean(),stop_diff=dd[:,0].sum(),target_diff=dd[:,1].sum(),size_diff=dd[:,2].sum(),plan_reason_diff=dd[:,3].sum(),rejection_diff=(np.where(signal,g[:,3],'NO_TRADE')!=np.where(other,z[:,3],'NO_TRADE')).sum()))
            print(date,w,flush=True)
    saved=OUT/'registry_reference'
    saved.mkdir(exist_ok=True)
    for fname in ('feature_parity','prediction_parity','decision_parity','near_threshold','warmup_replay_comparison'):
        src=OUT/(fname+'.csv')
        if src.exists() and not (saved/src.name).exists():
            import shutil
            shutil.copyfile(src,saved/src.name)
    for name,rows in [('feature_parity',fs),('prediction_parity',ps),('decision_parity',ds),('near_threshold',near)]:pd.DataFrame(rows).to_csv(OUT/(name+'.csv'),index=False)
    by=['model','bars']
    p=pd.DataFrame(ps).groupby(by,sort=False).agg({'rows':'sum','bad_features':'sum','nan_diff':'sum','initial_bad':'sum','max_abs':'max','max_rel':'max','max_raw':'max','max_cal':'max','max_ev':'max','bad_ev':'sum','bad_prob':'sum'})
    d=pd.DataFrame(ds)
    q=d.drop_duplicates(['symbol','date',*by]).groupby(by,sort=False).agg({'eligible_cuts':'sum','cut_mismatch':'sum','max_cut':'max','signals':'sum','entry_diff':'sum','agreement':'mean'})
    report=p.join(q).join(d.groupby(by,sort=False)[['stop_diff','target_diff','size_diff','plan_reason_diff','rejection_diff']].sum())
    report.to_csv(OUT/'warmup_replay_comparison.csv')
if __name__=='__main__':compare()

