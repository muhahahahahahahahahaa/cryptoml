from .replay import *
REQUIRED='baseline_reproduction threshold_audit exit_policy_leaderboard matched_exit_comparison stop_loss_comparison take_profit_comparison holding_period_comparison trailing_stop_comparison break_even_comparison partial_tp_comparison structure_exit_comparison cost_filter_comparison exit_efficiency mfe_mae_analysis timeout_analysis monthly_returns monthly_trade_counts recent_performance symbol_performance market_regime_performance cost_stress_test latency_stress_test statistical_validation recommendation_examples leakage_audit resource_usage'.split()
def verify(scope,publish=False):
    root=ROOT/scope;r=REPORT/scope
    if not publish:run(scope,True)
    def read(k):return pd.read_csv(r/(k+'.csv'))
    tab={k:read(k) for k in REQUIRED}
    require(all(len(v) for v in tab.values()),'empty')
    board=tab['exit_policy_leaderboard'].set_index(['entry','policy']).sort_index()
    require(len(board)==120 and board.index.is_unique and board.error.max()<1e-6,'board')
    require(tab['leakage_audit'].locked.all() and tab['baseline_reproduction'].max_error.max()<1e-6,'baseline')
    require((board.trades+board.rejected==board.signals).all(),'coverage')
    months=tab['monthly_returns'].groupby(['entry','policy'])
    require((months.size()==42).all(),'months')
    np.testing.assert_allclose(months.trades.sum(),board.trades)
    np.testing.assert_allclose(months.equity.last(),board.final)
    for key in ['symbol_performance','market_regime_performance']:
        for _,g in tab[key].groupby('axis'):
            grouped=g.groupby(['entry','policy'])
            np.testing.assert_allclose(grouped.trades.sum(),board.trades)
            np.testing.assert_allclose(grouped.net.sum(),board.final-1000,atol=1e-7)
    st=tab['statistical_validation']
    require(len(st)==232 and st.adjusted.between(0,1).all(),'inference')
    np.testing.assert_allclose(np.minimum(st.p*len(st),1),st.adjusted,atol=1e-10)
    if scope=='full':
        require(len(tab['cost_stress_test'])==len(tab['latency_stress_test'])==108,'stress')
        require((r/'FINDINGS.md').stat().st_size>200 and (r/'exit_dashboard.html').stat().st_size>10000,'publication')
        v=pd.read_csv(VR/'portfolio_comparison.csv')
        for e,(model,policy) in ENTRIES.items():
            ref=v[(v.model==model)&(v.policy==policy)&(v.latency==1)&(v.cost_scale==1)].iloc[0]
            np.testing.assert_allclose(board.loc[(e,'base'),['trades','final','signals','total']].astype(float),
                ref[['trades','final','signals','total']].astype(float),atol=1e-7)
    hashes={str(p.relative_to(r)):sha(p) for p in r.iterdir() if p.suffix in ['.csv','.html','.md']}
    for e,name in board.index:
        p=root/'evaluations'/e/(name+'.parquet')
        hashes[str(p.relative_to(root))]=sha(p)
    if publish:save(root/'published.json',hashes)
    else:require(load(root/'published.json')==hashes,'report drift')
    print('Verified',scope,len(hashes),'files',flush=True)
if __name__=='__main__':verify(sys.argv[1],'--publish' in sys.argv)

