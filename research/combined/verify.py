from .run import run
from .config import *
def verify(publish=False):
    root=ROOT/'full';r=REPORT/'full'
    if not publish:run('full',True)
    def read(k):return pd.read_csv(r/(k+'.csv'))
    names='baseline_reproduction combined_policy_leaderboard factor_effects factor_interactions matched_candidate_comparison portfolio_comparison trade_outcome_summary timeout_analysis monthly_returns monthly_trade_counts recent_performance recent_cost_stress symbol_performance regime_performance cost_latency_stress walk_forward_selection selection_stability statistical_validation concentration_analysis recommendation_examples accounting_audit leakage_audit resource_usage cost_filter_audit'.split()
    for k in names:require(len(read(k))>0,k)
    require(load(r/'experiment_manifest.json')==load(ROOT/'experiment_manifest.json'),'protocol')
    tab=read('combined_policy_leaderboard').set_index(['entry','policy']).sort_index()
    require(len(tab)==64 and tab.index.is_unique and tab.reconciliation.max()<1e-6,'portfolios')
    require(len(read('baseline_reproduction'))==20 and len(read('cost_latency_stress'))==576 and len(read('recent_cost_stress'))==4608,'grid')
    require(len(read('concentration_analysis'))==64 and len(read('factor_effects'))==64 and len(read('factor_interactions'))==176,'effects')
    require(read('leakage_audit').locked.all() and read('leakage_audit').latest_exit.max()<=LOCK,'lock')
    for name in ['regime_performance','symbol_performance']:
        for _,g in read(name).groupby('axis'):
            groups=g.groupby(['entry','policy'])
            np.testing.assert_array_equal(groups.n.sum(),tab.trades)
            np.testing.assert_allclose(groups.pnl.sum(),tab.final-1000,atol=1e-6)
    mon=read('monthly_returns').groupby(['entry','policy'])
    require((mon.size()==42).all(),'months')
    np.testing.assert_allclose(mon.equity.last(),tab.final)
    np.testing.assert_array_equal(mon.trades.sum(),tab.trades)
    st=read('statistical_validation')
    require(len(st)==120 and (st.low<=st.high).all(),'interval')
    np.testing.assert_allclose(st.adjusted,np.minimum(1,st.raw_p*st.family),atol=1e-9)
    seq=read('walk_forward_selection')
    require((seq.history_before<seq.start).all() and seq[seq.fold<2].choice.eq('cash').all(),'walk')
    require((r/'combined_dashboard.html').stat().st_size>10000 and (r/'FINDINGS.md').stat().st_size>200,'presentation')
    files={p.name:sha(p) for p in r.iterdir() if p.suffix in ['.csv','.json','.html','.md']}
    files['daily.parquet']=sha(root/'daily.parquet')
    for e,p in tab.index:
        f=root/'evaluations'/e/(p+'.parquet')
        files[str(f.relative_to(root))]=sha(f)
    if publish:save(root/'published.json',files)
    else:require(load(root/'published.json')==files,'changed artifact')
    print('Verified',len(files),'published files')
if __name__=='__main__':verify('--publish' in sys.argv)

