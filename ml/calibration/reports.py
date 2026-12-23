from collections import defaultdict
import time
import numpy as np
import pandas as pd
from .engine import ROOT,REPORT,atomic,checked,load,stream_jobs,sha,save,fingerprint,require,CFG
from .core import PROBS,METHODS,RULE_NAMES,policies
from .metrics import stats,calibration,ranking,bootstrap

KEY=['experiment','variant','market','direction','model','method']
GROUP=KEY+['fold','symbol']


def align(a,b):
    cols=['symbol','decision_time','label_end_time','y']
    require(a[cols].equals(b[cols]) and not a.duplicated(cols[:2]).any(),'matched key mismatch')


def analyse(f,meta,cp,start,end,limits):
    out=defaultdict(list)
    arrays={k:f[k].to_numpy() for k in 'decision_time y gross_return net_return net_r_multiple mfe_percent mae_percent holding_minutes strategies data_quality_valid'.split()}
    groups=dict(f.groupby('symbol',sort=False).indices)
    groups['ALL']=slice(None)
    for method in METHODS:
        q=f[[method+'_'+k for k in PROBS]].to_numpy()
        cuts=cp['cuts'][method]
        arrays['ev']=f[method+'_expected_net_return'].to_numpy()
        arrays['er']=f[method+'_expected_net_r'].to_numpy()
        for sym,ix in groups.items():
            g=dict(meta,symbol=sym,method=method,nested=method==cp['winner'])
            a={k:v[ix] for k,v in arrays.items()}
            a['side']=1 if meta['direction']=='long' else -1
            p=q[ix]
            calibration(p,a['y'],g,out)
            valid=a['data_quality_valid']
            ev=a['er']
            net=a['net_return']
            out['fold'][-1]['rank_ic']=ranking(ev,net)
            masks=policies(ev,p[:,0],cuts,valid,limits)
            for name,mask in masks.items():
                row=dict(g,policy=name,**stats(a,mask,valid))
                if sym=='ALL':
                    for days in [1,7,28]:
                        lo,hi=bootstrap(a['decision_time'],net,mask & np.isfinite(net),days,start,end)
                        row[f'lo{days}'],row[f'hi{days}']=lo,hi
                out['policies'].append(row)
            for i,name in enumerate(RULE_NAMES):
                if meta['market']=='spot' and name in ('oi','funding'): continue
                eligible=valid & ((a['strategies'] & (1<<i))!=0)
                for policy in ['all','positive']:
                    out['strategy'].append(dict(g,strategy=name,policy=policy,
                                                **stats(a,eligible & masks[policy],eligible)))
            bucket=np.searchsorted(cuts[5:],ev,side='right')
            for i in range(10):
                v=valid & (bucket==i)
                ok=v & np.isfinite(net)
                out['deciles'].append(dict(g,decile=i+1,n=int(ok.sum()),
                    expected=a['ev'][ok].mean() if ok.any() else np.nan,
                    net=net[ok].mean() if ok.any() else np.nan))
    return out


def csv(frame,path):
    atomic(path,lambda p:frame.to_csv(p,index=False,float_format='%.10g'))


def summary(p):
    p=p[p.symbol=='ALL'].copy()
    allrows=[]
    for key,g in p.groupby(KEY+['policy']):
        x=dict(zip(KEY+['policy'],key))
        n=g.realized.sum()
        observed=g.net.dropna()
        x.update(eligible=g.eligible.sum(),selected=g.selected.sum(),realized=n,
                 coverage=g.selected.sum()/max(g.eligible.sum(),1),folds=len(observed),
                 positive_fold_ratio=(observed>0).mean(),worst_fold=observed.min(),
                 worst_id=g.fold.loc[observed.idxmin()] if len(observed) else '',
                 low_sample=n<500,unstable=len(observed)<4 or (observed>0).mean()<.6)
        for col in ['tp','sl','timeout','gross','net','expected','expected_r','realized_r','cost','funding','holding_minutes','mfe','mae']:
            x[col]=(g[col]*g.realized).sum()/n if n else np.nan
        x['profit_factor']=g.positive_sum.sum()/g.negative_sum.sum() if g.negative_sum.sum() else np.nan
        allrows.append(x)
    return pd.DataFrame(allrows)


def publish(frames,folder):
    fold=frames['fold']
    policy=frames['policies']
    nested=fold[fold.nested].assign(method='prior_choice')
    allfold=pd.concat([fold,nested])
    leaderboard=allfold[allfold.symbol=='ALL'].groupby(KEY,as_index=False).agg(
        n=('n','sum'),folds=('fold','size'),log_loss=('log_loss','mean'),brier=('brier','mean'),
        ece=('ece','mean'),mce=('mce','max'),tp_auc=('tp_auc','mean'),tp_ap=('tp_ap','mean'),
        rank_ic=('rank_ic','mean'),loss_sd=('log_loss','std'))
    summary_table=summary(pd.concat([policy,policy[policy.nested].assign(method='prior_choice')]))
    tables={'calibration_leaderboard':leaderboard,'calibration_class_metrics':frames['class'],
        'calibration_probability_bins':frames['bins'],'calibration_fold_metrics':fold,
        'expected_value_summary':summary_table,'expected_vs_realized':policy[GROUP+['policy','realized','expected','net','expected_r','realized_r']],
        'ev_deciles':frames['deciles'],'signal_policy_comparison':policy,
        'strategy_ev_comparison':frames['strategy'],'symbol_ev_comparison':policy[(policy.symbol!='ALL') & (policy.policy=='positive')],
        'calibration_leakage_audit':frames['audit'],'calibration_resources':frames['resources']}
    paired=policy[policy.experiment=='matched'].merge(fold[GROUP+['rank_ic','log_loss','tp_auc','tp_ap','brier']],on=GROUP)
    keys=[k for k in GROUP if k!='variant']+['policy']
    def subset(kind):
        return paired[paired.variant.str.contains(kind)].drop(columns='variant')
    matched=subset('technical').merge(subset('enriched'),on=keys,suffixes=('_tech','_enriched'),validate='1:1')
    require(len(matched)*2==len(paired),'unmatched')
    for col in ['net','tp','log_loss','brier','rank_ic','tp_ap','tp_auc']:
        matched['delta_'+col]=matched[col+'_enriched']-matched[col+'_tech']
    tables['matched_futures_ev']=matched
    cost=policy[GROUP+['policy','cost','funding','net','realized']]
    tables['cost_stress_test']=pd.concat([cost.assign(multiplier=k,stressed_net=cost.net+(1-k)*cost.cost)
                                          for k in [.5,1.,1.5,2.]])
    for name,frame in tables.items(): csv(frame,folder/(name+'.csv'))
    from .dashboard import build
    build(frames,folder/'calibration_dashboard.html')
    print('Configurations',len(summary_table),'reports',folder,flush=True)

def report(args):
    root=ROOT/args.scope
    folder=REPORT/args.scope
    started=time.monotonic()
    blocks=defaultdict(list)
    jobs=stream_jobs(args.scope=='pilot')
    total=sum(len(g)-1 for g in jobs.values())
    i=0
    for (exp,v,model),folds in jobs.items():
        for name,_,start,end in folds[1:]:
            path=root/exp/v/model/(name+'.parquet')
            import os
            deadline=time.monotonic()+600
            while os.getenv('CAL_FOLLOW')=='1' and not path.with_suffix('.json').exists():
                require(time.monotonic()<deadline,'writer timeout')
                time.sleep(2)
            cp=checked(path,load(path.with_suffix('.json'))['signature'])
            require(cp['max_train_end']<start and cp['max_eval_end']<end<=CFG.lock,'time')
            meta=dict(experiment=exp,variant=v,market=v.split('_')[0],direction=v.split('_')[-1],model=model,fold=name)
            tick=time.monotonic()
            f=pd.read_parquet(path)
            require(len(f)==cp['rows'] and not f.duplicated(['symbol','decision_time']).any(),'count')
            if exp=='matched' and 'enriched' in v:
                other=root/exp/v.replace('enriched','technical')/model/path.name
                align(f,pd.read_parquet(other,columns=['symbol','decision_time','label_end_time','y']))
            data=analyse(f,meta,cp,start,end,args.thresholds)
            for key,rows in data.items(): blocks[key].append(pd.DataFrame(rows))
            audit={k:cp[k] for k in ['rows','train_rows','max_train_end','validation_start','max_eval_end','winner','sha']}
            blocks['audit'].append(pd.DataFrame([dict(meta,**audit,matched_checked=exp=='matched' and 'enriched' in v)]))
            blocks['resources'].append(pd.DataFrame([dict(meta,report_seconds=time.monotonic()-tick,
                                                     **{k:cp[k] for k in ['seconds','bytes','peak_mb']})]))
            del f,data
            i+=1
            elapsed=time.monotonic()-started
            print(f'{i}/{total} {v} {model} {name} {elapsed:.1f}s ETA {elapsed*(total/i-1):.1f}s',flush=True)
    publish({k:pd.concat(v,ignore_index=True) for k,v in blocks.items()},folder)
    import psutil
    print('Complete',time.monotonic()-started,psutil.Process().memory_info().peak_wset/2**20)

