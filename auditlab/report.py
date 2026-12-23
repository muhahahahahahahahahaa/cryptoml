"""Freeze a reproducible, read-only live snapshot and its dependency tables."""
from .replay import *
from backend.routes.paper_v1 import FILE,read
from backend.routes.readiness import reference
from paperlab.models import V,sha
from paperlab.state import START
from ml.walk_forward import split
from datetime import datetime,timezone
import sqlite3
from contextlib import closing

def iso(t):
    if t:return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def export(name,rows):
    pd.DataFrame(rows).to_csv(OUT/(name+'.csv'),index=False)
def report():
    models=registry()
    diag=read('health')['data']['readiness']
    clock=diag['as_of']
    reg,deps=reference()
    warm=[];blocks=[];boot=[];inputs=[];thresholds=[];fresh=[]
    with closing(sqlite3.connect(FILE.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        for s,x in diag['symbols'].items():
            n,l,r=db.execute('select count(*),min(t),max(t) from bars where s=? and t>=? and t<?',(s,START,clock//MIN*MIN)).fetchone()
            boot.append(dict(symbol=s,minutes=n,first=iso(l),end_exclusive=iso(r+MIN) if r else None,internal_missing=(r-l)//MIN+1-n if n else None,valid_score_bootstrap=False,diagnostic_trades=0))
            for tf,g in x['frames'].items():
                warm.append(dict(symbol=s,timeframe=tf,**g,earliest_utc=iso(g['estimate']),type='unchanged common safety gate',market=x['market']))
            for e,v in x['entries'].items():
                thresholds.append(dict(symbol=s,entry=e,**v,earliest_utc=iso(v['estimated_ms']),prior_days=30 if e=='E3' else None,minimum_scores=500 if e=='E3' else None,pooled_count=diag['scores']['count'] if e=='E3' else None))
            vals=json.loads(db.execute('select v from kv where k=?',('features:'+s,)).fetchone()[0])['values']
            for k,m in x['models'].items():
                for order,col in enumerate(reg[k]['columns']):
                    d=next(d for d in deps if d['feature']==col)
                    reason='schema missing' if col not in vals else 'minimum history' if col in m['below_minimum'] else 'common safety gate (not feature minimum)' if col in m['gated_inputs'] else 'native NaN permitted' if vals[col] is None else ''
                    row=dict(symbol=s,model=k,ordinal=order,feature=col,source=d['source'],available=vals.get(col) is not None,minimum=d['min_bars'],reason=reason,asof=iso(x['last_feature_close']))
                    inputs.append(row)
                    if col in m['gated_inputs'] or col in m['absent'] or col in m['below_minimum']:blocks.append(row)
    metrics=pd.read_csv('reports/retraining_v2/full/fold_metrics.csv')
    for k,(_,j) in models.items():
        d=V/k/j['fold']
        meta=json.loads((d/'manifest.json').read_text())
        if meta['end']>DEV:raise ValueError('locked')
        train=[];total=0
        for s in SYMS:
            z=json.loads((DATA/'spot_long/v1'/(s+'.json')).read_text())
            p=pq.ParquetFile(DATA/z['targets'])
            cols=['decision_time','label_end_time']
            for i in range(p.num_row_groups):
                for c in cols:
                    if p.metadata.row_group(i).column(p.schema.names.index(c)).statistics.max>=DEV:raise ValueError('locked target')
            f=p.read(columns=cols).to_pandas()
            times=f.decision_time.to_numpy()
            ix=split(times,f.label_end_time.to_numpy(float,na_value=np.nan),(meta['fold'],meta['left'],meta['start'],meta['end']))[0]
            train.extend([int(times[ix].min()),int(times[ix].max())]);total+=ix.sum()
        if total!=meta['n']:raise ValueError('population')
        v=metrics[(metrics.model==k)&(metrics.fold=='2025-06')&(metrics.method=='logistic')].iloc[0]
        fresh.append(dict(model=k,window_start=iso(meta['left']),first_training_decision=iso(min(train)),training_cutoff=iso(j['cutoff']),training_population=total,
            per_symbol=json.dumps(meta['symbols']),age_days=(clock-j['cutoff'])/DAY,selection_latest_eligible_decision=iso(max(train)),selection_exclusive_bound=iso(meta['start']),
            calibration_end=iso(j['calibration_end']),calibration_count=j['prior_rows'],schema_sha256=sha(d/'features.json'),manifest_sha256=j['manifest'],artifact_sha256=j['version'],features=len(j['columns']),classes=str(j['classes']),preprocessing=j['preprocessing'],status=j['status'],validation_n=v.n,log_loss=v.log_loss,brier=v.brier,tp_auc=v.tp_auc,latest_fold=max(p.name for p in (V/k).glob('20??-??') if (p/'manifest.json').exists())))
    for name,rows in [('feature_dependencies',deps),('model_input_requirements',inputs),('warmup_requirements',warm),('blocking_features',blocks),('threshold_readiness',thresholds),('model_freshness',fresh),('bootstrap_availability',boot)]:export(name,rows)
    diag.pop('dependencies')
    diag.update(snapshot=iso(clock),policy='UNCHANGED_503',shortening_approved=False,bootstrap_scores=0)
    (OUT/'readiness_summary.json').write_text(json.dumps(diag,indent=2,allow_nan=False))
    print(diag['snapshot'],diag['symbols']['BTCUSDT']['entries'],flush=True)
if __name__=='__main__':report()

