from .metrics import *

def report(scope):
    t0=time.monotonic()
    root=ROOT/scope;r=REPORT/scope
    j=load(root/'replayed.json')
    require(j['ok'],'replay')
    board=[];recent=[];months=[];groups=[];pairs=[];eff=[];examples=[];leak=[];stat=[];reject=[]
    times=np.arange(COMMON,LOCK,DAY)
    periods={'common':(COMMON,LOCK),**{k:(max(a,COMMON),b) for k,(a,b) in recent_ranges().items() if k in ['2022','2023','2024','2025','last6','last12','last24']}}
    candidates={};base={};daily={};signals={}
    tasks=list(schedule(scope))
    for i,(e,name,c,mode,cap) in enumerate(tasks,1):
        d=folder(scope,e,name,c)
        require(valid(d,j['signature']),'checkpoint')
        l,b,z=[pd.read_parquet(d/(k+'.parquet')) for k in ['ledger','daily','decisions']]
        error=reconcile(l,b,c)
        l=enrich(l)
        key=dict(entry=e,policy=name)
        info=dict(**key,cost_scale=c.costs,latency=c.latency)
        record=dict(**info,**metrics(l,b),signals=len(z),rejected=(z.portfolio!=0).sum(),error=error)
        if mode not in (5,6,10):record['be_count']=0
        record['cap_rejected_at_sizing']=int((z.portfolio==21).sum())
        board.append(record)
        reject.append(dict(**info,**{label:(z.portfolio==n).sum() for n,label in enumerate(CODES)}))
        if c.costs!=1 or c.latency!=1:continue
        diag=efficiency(l)
        record.update(diag)
        eff.append(dict(**key,**diag))
        parquet(l,root/'evaluations'/e/(name+'.parquet'))
        if e not in signals:
            stream=pd.read_parquet(ROOT/'frozen'/(e+'.parquet'))
            if scope=='pilot':stream=stream[stream.asset==0]
            signals[e]=stream.reset_index(drop=True)
        stream=signals[e]
        if cap:
            reject_cap=.0012/stream.risk>cap
            record.update(cap_rejected=int(reject_cap.sum()),cap_low=int((reject_cap&(stream.risk<.01)).sum()),
                          cap_high=int((reject_cap&(stream.risk>=.01)).sum()))
        examples.extend(recommendation(e,name,stream,z,l))
        if len(l):
            ix=l.entry_row.to_numpy(int)
            np.testing.assert_array_equal(stream.signal.iloc[ix],l.signal)
            np.testing.assert_array_equal(stream.asset.iloc[ix],l.asset)
        leak.append(dict(**key,start=stream.decision_time.min(),last_decision=stream.decision_time.max(),
            max_exit_ms=START+l.exit.max()*M,late=(z.portfolio==17).sum(),clock=len(z),frozen=sha(ROOT/'frozen'/(e+'.parquet')),
            locked=stream.decision_time.max()<LOCK and (l.exit<N).all(),min_latency=(l.entry-l.signal).min()))
        m=pd.read_parquet(d/'matched.parquet').set_index('entry_row')
        candidates[e,name]=pd.DataFrame(dict(r=m.net/m.initial_risk,net=m.net))
        require(len(m)==(z.independent==0).sum(),'matched counts')
        eq=b.equity.to_numpy()
        ret=eq/np.r_[1000.,eq[:-1]]-1
        daily[e,name]=ret
        for label,(a,end) in periods.items():
            q=(times>=a)&(times<end)
            x=ret[q];path=np.r_[1.,np.cumprod(1+x)]
            closed=l[(l.entered>=a)&(l.entered<end)]
            recent.append(dict(**key,period=label,trades=len(closed),total=path[-1]-1,
                dd=(1-path/np.maximum.accumulate(path)).max(),mean_r=closed.R.mean()))
        mon=pd.to_datetime(times,unit='ms').to_period('M')
        counts=pd.to_datetime(l.entered,unit='ms').dt.to_period('M').value_counts()
        for date,vals in pd.Series(ret).groupby(mon):
            months.append(dict(**key,month=str(date),trades=counts.get(date,0),total=(1+vals).prod()-1,equity=eq[vals.index[-1]]))
        for axis,labels in [('trend',['bull','bear','sideways','unknown']),('volatility',['low','high','unknown']),('symbol',SPOT)]:
            for state in labels:
                g=l[l[axis]==state]
                groups.append(dict(**key,axis=axis,state=state,trades=len(g),net=g.net.sum(),mean_r=g.R.mean(),win=(g.net>0).mean()))
        if i%12==0:progress(i,120,t0)
    for e in ENTRIES:
        common=candidates[e,'base'].index
        for name in PLANS:common=common.intersection(candidates[e,name].index)
        for name in PLANS:
            old=candidates[e,'base'];cur=candidates[e,name]
            both=old.index.intersection(cur.index)
            pairs.append(dict(entry=e,policy=name,clock=len(signals[e]),eligible=len(cur),paired=len(both),
                base_r=old.r.loc[both].mean(),mean_r=cur.r.loc[both].mean(),delta_r=(cur.r.loc[both]-old.r.loc[both]).mean(),
                common_n=len(common),common_r=cur.r.loc[common].mean(),common_base_r=old.r.loc[common].mean()))
            if name=='base':continue
            for block in (7,28):
                x=daily[e,name]-daily[e,'base']
                lo,hi,p=bootstrap(x,block)
                stat.append(dict(entry=e,policy=name,block=block,n=len(x),delta_daily=x.mean(),low=lo,high=hi,p=p))
    stat=pd.DataFrame(stat)
    stat['adjusted']=np.minimum(1,stat.p*len(stat))
    gr=pd.DataFrame(groups)
    tab=pd.DataFrame(board)
    primary=tab[(tab.cost_scale==1)&(tab.latency==1)].copy()
    for label,data in dict(exit_policy_leaderboard=primary,matched_exit_comparison=pairs,monthly_returns=months,
        monthly_trade_counts=pd.DataFrame(months)[['entry','policy','month','trades']],recent_performance=recent,
        market_regime_performance=gr[gr.axis!='symbol'],symbol_performance=gr[gr.axis=='symbol'],cost_stress_test=tab[(tab.latency==1)&tab.policy.isin(STRESS)],
        latency_stress_test=tab[(tab.cost_scale==1)&tab.policy.isin(STRESS)],statistical_validation=stat,
        recommendation_examples=examples,leakage_audit=leak,signal_rejections=reject,exit_efficiency=eff,
        mfe_mae_analysis=pd.DataFrame(eff).filter(regex='^entry|^policy|mfe|mae|reach|recover|conditional'),
        timeout_analysis=pd.DataFrame(eff).filter(regex='^entry|^policy|timeout'),threshold_audit=pd.read_csv(REPORT/'audit/threshold_audit.csv'),
        statistical_audit=pd.read_csv(REPORT/'audit/statistics.csv')).items():csv(pd.DataFrame(data),r/(label+'.csv'))
    for label,pattern in dict(stop_loss='sl',take_profit='tp',holding_period='hold|time_only',trailing_stop='trail',
        break_even='be|half_be',partial_tp='half|ladder',structure_exit='swing|support|resistance|invalidate|reversal',cost_filter='cost').items():
        csv(primary[primary.policy.str.match('base|'+pattern)],r/(label+'_comparison.csv'))
    csv(pd.DataFrame([dict(stage='replay',seconds=j['seconds'],peak_mib=j['peak_mib'],runs=j['count']),
        dict(stage='reports',seconds=time.monotonic()-t0,peak_mib=psutil.Process().memory_info().peak_wset/2**20,
        bytes=sum(p.stat().st_size for p in root.rglob('*') if p.is_file()))]),r/'resource_usage.csv')
    print('Reports',scope,len(tab),flush=True)
if __name__=='__main__':report(sys.argv[1])

