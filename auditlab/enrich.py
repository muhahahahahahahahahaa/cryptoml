"""Render dependency edges and attach measured blockers to the frozen snapshot."""
import json
from pathlib import Path
from ml.feature_registry import LEVEL,SCALED
import pandas as pd
from backend.routes.readiness import reference,TF
OUT=Path('reports/live_readiness_audit')
def edges():
    reg,deps=reference()
    links=set()
    def add(parent,child,role='requires'):
        if parent!=child:links.add((parent,child,role))
    for d in deps:
        name=d['feature'];tf=d['source'];key=name.split('_',1)[1] if name.startswith('tf') else name
        for frame in (TF if tf=='all' else [tf]):
            calc=frame+'/'+key
            for parent in d['parents'].split():
                if parent in ('from','closed','1440','1m','15m','+','OHLCV','flow','and','taker','trades'):continue
                if d['calculation'].endswith('.aggregate'):continue
                source='1m' if name.startswith(('vp_','distance_v','distance_poc','inside_value','value_area')) and parent!='close' else frame
                if tf=='all' and parent in ('atr_14','close') and frame!='15m':continue
                add(source+'/'+parent,calc)
            if d['calculation'].endswith('.aggregate'):add('1m/'+key,calc)
            add(calc,'X/'+name,'as-of')
        for k in reg:
            if d[k]:
                add('X/'+name,k,'selected')
                if name in LEVEL|SCALED:
                    add('15m/close','X/'+name,'preprocessing')
    for k,e in [('M0','E1'),('M3','E3')]:
        for source in [k,'OOF/'+k,'15m/atr_14','15m/close']:add(source,'EV/'+k)
        add('EV/'+k,e)
        add('OOF/p99' if e=='E1' else 'prior30d/M3/p99.5',e)
    for policy in ['P00','P06','P10','P15']:
        for source in ['15m/atr_14','15m/close','filters/tick']:add(source,policy)
        if policy=='P15':add('12bps/0.15R',policy)
        add(policy,'risk')
    for p in ['portfolio/equity','portfolio/cash','portfolio/positions','portfolio/halt','portfolio/cooldown','portfolio/drawdown','97x15m/close','1m/quote_asset_volume','filters/quantity','filters/notional','quote/ask','quote/size','quote/spread']:add(p,'risk')
    for a in ['E1','E3','risk','quote/bid','quote/ask','quote/timestamp','filters/tick','1m/open','1m/high','1m/low','1m/close']:add(a,'paper','policy or execution path')
    pd.DataFrame(sorted(links),columns=['parent','child','relation']).to_csv(OUT/'dependency_edges.csv',index=False)
def enrich():
    edges()
    load=lambda k:pd.read_csv(OUT/(k+'.csv'))
    f=load('feature_parity')
    summary=json.loads((OUT/'readiness_summary.json').read_text())
    a=load('warmup_replay_comparison')
    summary['replay']=a.to_dict(orient='records')
    summary['measured_divergence_503']={}
    for k in ('M0','M3'):
        z=f[(f.bars=='503')&(f.model==k)&(f.bad>0)].groupby('feature').bad.sum()
        summary['measured_divergence_503'][k]=z.to_dict()
    summary['E3_sensitivity']=load('m3_common_prior_sensitivity').groupby('bars')[['eligible','hits','cut_changes','decision_changes']].sum().to_dict('index')
    (OUT/'readiness_summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    b=load('blocking_features')
    def drift(m,w):
        z=f[(f.bars==str(w))&(f.model==m)].groupby('feature').bad.sum()
        return z.to_dict()
    for w in (125,503,750):
        counts={k:drift(k,w) for k in ('M0','M3')}
        b['all_symbols_diff_rows_'+str(w)]=[counts[r.model].get(r.feature,0) for r in b.itertuples()]
    b.to_csv(OUT/'blocking_features.csv',index=False)
    print(summary['measured_divergence_503'])
if __name__=='__main__':enrich()

