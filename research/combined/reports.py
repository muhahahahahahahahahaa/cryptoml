"""Separate attribution, matched candidate comparisons and continuous portfolio returns."""
from .metrics import *
from .statistics import infer
def report():
    root=ROOT/'full';r=REPORT/'full'
    j=load(root/'replayed.json')
    require(j['count']==576,'runs')
    start=time.monotonic()
    primary=[];grid=[];mon=[];short=[];groups_out=[];examples=[];pairs=[];audit=[];stable=[];exclude=[];filters_out=[]
    port={};mat={};daily=[]
    seq=pd.read_csv(r/'walk_forward_selection.csv')
    ctr=0
    for e in ENTRIES:
        stream_all=stream('full',e)
        ids=stream_all[stream_all.signal<=CUTOFF]
        eligible={}
        for p in POL:
            for cost,lat in GRID:
                d=path('full',e,p,cost,lat)
                l,b,z=read(d)
                l=enrich(l)
                info=dict(entry=e,policy=p,cost_scale=cost,latency=lat)
                x=returns(b)
                short.extend(recent(info,x,l))
                grid.append(dict(**info,total=b.equity.iloc[-1]/1000-1,final=b.equity.iloc[-1],minute_dd=b.peak_drawdown.max(),
                    trades=len(l),net=l.net.sum(),rejected=(z.code>0).sum(),unresolved=l.unresolved.sum(),
                    risk_minutes=b.risk_minutes.sum(),daily_limit_minutes=b.loss_minutes.sum(),fees=l.commission.sum()+l.spread.sum()+l.slippage.sum()))
                ctr+=1
                if ctr%36==0:progress(ctr,576,start)
                if cost!=1 or lat!=1:continue
                regimes(l)
                row,monthly_rows=summary(info,l,b,z)
                row.update(**POL[p],**efficiency(l))
                daily.append(pd.DataFrame(dict(day=DAYS,equity=b.equity,ret=x,entry=e,policy=p)))
                mon.extend(monthly_rows)
                row['target_atr']=row['sl']*POL[p]['tp']
                row['tp_rate']=l.tp.mean()
                row['sl_rate']=l.sl.mean()
                row['timeout_rate']=l.timeout.mean()
                row['timeout_share']=row['timeout_net']/l.net.sum() if abs(l.net.sum())>1e-10 else np.nan
                row['estimated_bps']=12.
                row['mean_cost_r']=z.cost_r.mean()
                row['cap_excluded']=int((z.cost_r>.15).sum()) if POL[p]['cap'] else 0
                row['reconciliation']=abs(l.net.sum()+1000-row['final'])
                primary.append(row)
                groups_out.extend(groups(l,info))
                if p in ['P00','P15']:examples.extend(rec(e,p,z,l))
                parquet(l,root/'evaluations'/e/(p+'.parquet'))
                m=pd.read_parquet(d/'matched.parquet').set_index('entry_row')
                require((z.independent==0).sum()==len(m),'matched coverage')
                v=pd.Series(0.,index=ids.index)
                v.loc[m.index]=m.net/m.initial_risk
                eligible[p]=v.loc[m.index]
                idx=(ids.decision_time.to_numpy()-COMMON)//DAY
                mat[e,p]=np.bincount(idx,weights=v.to_numpy(),minlength=len(DAYS))
                port[e,p]=x
                audit.append(dict(**info,first_signal=int(z.signal.min()),last_signal=int(z.signal.max()),latest_exit=START+(l.exit.max()+1)*M,
                    late=(z.code==17).sum(),common_excluded=len(z)-len(ids),min_latency=(l.entry-l.signal).min(),
                    frozen_hash=sha(V1/'frozen'/(e+'.parquet')),locked=(l.exit<N).all()))
        common=eligible['P00'].index
        for p in POL:common=common.intersection(eligible[p].index)
        for p in POL:
            base=eligible['P00'];cur=eligible[p];overlap=base.index.intersection(cur.index)
            pairs.append(dict(entry=e,policy=p,candidates=len(ids),eligible=len(cur),paired=len(overlap),paired_delta_R=(cur.loc[overlap]-base.loc[overlap]).mean(),
                common_n=len(common),common_mean_R=cur.loc[common].mean(),common_base_R=base.loc[common].mean(),
                R_per_candidate=cur.sum()/len(ids),base_R_per_candidate=base.sum()/len(ids)))
        for multiplier in [1.,4/3]:
            risk=stream_all.risk*multiplier
            filters_out.append(dict(entry=e,atr=1.5*multiplier,bps=12,signals=len(risk),mean_cost_R=(.0012/risk).mean(),
                                pass_count=(.0012/risk<=.15).sum(),rejected=(.0012/risk>.15).sum()))
        for p in ['P00','P15','walk','cash']:
            if p=='cash':
                x=np.zeros(len(DAYS));opened=np.array([])
            else:
                l,b,z=read(path('full',e,p))
                x=returns(b);opened=START+l.entry.to_numpy()*M
                if p=='walk':
                    daily.append(pd.DataFrame(dict(day=DAYS,equity=b.equity,ret=x,entry=e,policy=p)))
                    examples.extend(rec(e,p,z,l))
                    for a in seq[(seq.entry==e)&(seq.choice=='cash')].itertuples():
                        candidates=stream_all[(stream_all.decision_time>=a.start)&(stream_all.decision_time<a.end)]
                        if len(candidates):
                            y=candidates.iloc[0]
                            examples.append(dict(entry=e,model=ENTRIES[e][0],market='Spot',direction='LONG',symbol=SPOT[int(y.asset)],
                                signal_time=int(y.decision_time)-1,policy='walk',exit_policy='cash',decision='NO_TRADE',reason='no qualified earlier history'))
            prev=None
            for a in seq[seq.entry==e].itertuples():
                choice=a.choice if p=='walk' else p
                data=x[(DAYS>=a.start)&(DAYS<a.end)]
                stable.append(dict(entry=e,policy=p,fold=a.fold,choice=choice,switched=prev is not None and choice!=prev,
                    total=np.prod(1+data)-1,trades=((opened>=a.start)&(opened<a.end)).sum()))
                prev=choice
        for p in ['P00','P15']:
            for tag in ['best_symbol','memes','majors','best_month','best_fold','winners','high','low']:
                l,b,z=read(path('full',e,p+'_'+tag))
                exclude.append(dict(entry=e,policy=p,diagnostic=tag,signals=len(z),trades=len(l),total=b.equity.iloc[-1]/1000-1,
                    minute_dd=b.peak_drawdown.max(),net=l.net.sum(),removed=len(stream_all)-len(z)))
    stats,fx=infer(port,mat)
    tab=pd.DataFrame(primary)
    gr=pd.DataFrame(groups_out);recent_tab=pd.DataFrame(short)
    parquet(pd.concat(daily,ignore_index=True),root/'daily.parquet')
    outputs=dict(combined_policy_leaderboard=tab,portfolio_comparison=tab,factor_effects=fx[fx.order==1],factor_interactions=fx[fx.order>1],
        matched_candidate_comparison=pairs,trade_outcome_summary=tab,timeout_analysis=tab[['entry','policy','target_atr','hold','timeout_rate','timeout_net','timeout_share','timeout_win','timeout_count','mean_hold']],
        monthly_returns=mon,monthly_trade_counts=pd.DataFrame(mon)[['entry','policy','month','trades']],
        recent_performance=recent_tab[(recent_tab.cost_scale==1)&(recent_tab.latency==1)],recent_cost_stress=recent_tab,
        symbol_performance=gr[gr.axis=='symbol'],regime_performance=gr[gr.axis!='symbol'],cost_latency_stress=grid,
        selection_stability=stable,statistical_validation=stats,concentration_analysis=exclude,recommendation_examples=examples,
        leakage_audit=audit,cost_filter_audit=filters_out)
    for label,data in outputs.items():csv(pd.DataFrame(data),r/(label+'.csv'))
    csv(pd.DataFrame([dict(stage='replay',seconds=j['seconds'],peak_mib=j['peak'],count=j['count']),
        dict(stage='reports',seconds=time.monotonic()-start,peak_mib=psutil.Process().memory_info().peak_wset/2**20,
        bytes=sum(p.stat().st_size for p in root.rglob('*') if p.is_file()))]),r/'resource_usage.csv')
    print('Reports complete',flush=True)
if __name__=='__main__':report()

