"""Cross-check published tables, fold clocks and all per-policy hashes."""
from .common import *
from .sim import edges,days

def verify(scope):
    root,r,sig=init(scope)
    names='signal_funnel signal_decay monthly_signal_coverage signal_rejection_reasons feature_drift prediction_drift ev_distribution ev_ranking_validation strategy_b_stress_test adaptive_threshold_comparison market_regime_performance walk_forward_selection selection_stability overfitting_metrics recent_performance day_trading_suitability strategy_validation_leaderboard validation_leakage_audit'.split()
    def read(n):return pd.read_csv(r/(n+'.csv'))
    tables={n:read(n) for n in names}
    require(all(len(f) for f in tables.values()),'empty table')
    drift=tables['feature_drift']
    available=(drift.missing_ref<1)&(drift.missing<1)
    require(drift.loc[available,'ks'].between(0,1).all(),'invalid KS distance')
    require(drift.loc[available,['psi','wasserstein']].ge(0).all().all(),'invalid drift')
    print('KS distances checked',int(available.sum()),'missing comparisons',int((~available).sum()))
    l=tables['validation_leakage_audit']
    require((l.train_end<l.start).all() and (l['last']<LOCK).all() and not l.duplicates.any(),'time')
    p=tables['monthly_signal_coverage']
    require((p.passed==p.executed+p.rejected).all(),'funnel')
    require(np.array_equal(p.rejected,tables['signal_rejection_reasons'][REASONS[1:]].sum(axis=1)),'rejections')
    seq=tables['walk_forward_selection']
    require((seq.history_exclusive<seq.start).all() and (seq.end<=LOCK).all(),'selector')
    require(len(seq)==22 and seq.groupby('mode').head(2).chosen.eq('cash').all(),'warmup')
    board=tables['strategy_validation_leaderboard']
    require(len(board)==84 and board.name.is_unique,'schedule')
    for row in board.itertuples():
        folder=root/'runs'/row.name
        hashes=load(folder/'complete.json')['hashes']
        require(hashes==[sha(folder/(k+'.parquet')) for k in ('ledger','daily','rejected')],'hash')
        b=pd.read_parquet(folder/'daily.parquet')
        t,ret=days(row.name,b)
        require(t[-1]+DAY==LOCK,'terminal date')
        np.testing.assert_allclose(row.final,1000*np.prod(ret+1),rtol=1e-9)
        if row.name in list(STRATS):
            a=p[(p.plan==row.name)&(p.symbol=='ALL')]
            require(a.executed.sum()==row.trades and a.passed.sum()==row.signals,'conversion')
    for folder in ('drift','predictions'):
        files=list((root/folder).rglob('*.parquet'))
        require(len(files)==29 and all(sha(p)==load(p.with_suffix('.json'))['sha'] for p in files),'missing '+folder)
    html=(r/'strategy_validation_dashboard.html').read_text(encoding='utf8')
    require('PAYLOAD' not in html and all('"name":"'+n+'"' in html for n in board.name),'dashboard')
    stages=['extract','simulation','verification','decay','performance']
    resources=pd.DataFrame([dict(stage=k,**load(root/(k+'.json'))) for k in stages])
    resources['artifact_bytes']=sum(p.stat().st_size for p in root.rglob('*') if p.is_file() and 'schema_check' not in str(p) and 'pilot_read_check' not in str(p))
    csv(resources,r/'validation_resources.csv')
    save(root/'published.json',{p.name:sha(p) for p in r.iterdir() if p.suffix in ('.csv','.html','.md')})
    print('Verified',scope,len(board),'portfolios',int(board.trades.sum()),'trades')
if __name__=='__main__':launch(verify)

