"""Cross-file report checks and independent per-trade settlement replay."""
from .engine import *
import pyarrow.parquet as pq

def verify():
    require(gate()==load(OUT/'full/verified.json')['signature'],'source')
    csvread=lambda key:pd.read_csv(REPORT/(key+'.csv'))
    result=csvread('portfolio_summary').set_index('scenario')
    require(len(result)==len(list(scenarios(False))) and result.index.is_unique,'scenario list')
    book=tapes()
    equity=pd.read_parquet(REPORT/'portfolio_equity.parquet')
    ledger=pd.read_parquet(REPORT/'trade_ledger.parquet')
    require((ledger.exit_minute_ms<LOCK).all() and (ledger.signal_ms<ledger.entry_ms).all(),'cutoff')
    require(equity.date.max()<pd.Timestamp(LOCK,unit='ms',tz='UTC'),'equity lock')
    checks=[]
    rejected={}
    for block in pd.read_csv(REPORT/'rejected_signals.csv',chunksize=200000):
        require(block.signal_ms.lt(LOCK).all() and block.decision.eq('NO_TRADE').all(),'rejections')
        for k,n in block.scenario.value_counts().items():rejected[k]=rejected.get(k,0)+n
    eqs=equity.groupby('scenario').indices
    deals=ledger.groupby('scenario').indices
    for name,r in result.iterrows():
        l=ledger.iloc[deals.get(name,[])]
        b=equity.iloc[eqs[name]]
        require(len(l)==r.trades and rejected.get(name,0)==r.rejected,'counts')
        np.testing.assert_allclose([b.equity.iloc[-1],1000+l.net.sum(),1000*(1+b.daily_return).prod()],r.final,atol=1e-6,rtol=0)
        np.testing.assert_allclose(b.cash+b.reserved+b.unrealized,b.equity,atol=1e-6,rtol=0)
        # Reconstruct all daily mark-to-market balances from closed trades, currently
        # open quantities, settlement cashflows and independent calendar indexing.
        first=(b.date.iloc[0].value//1000000-START)//M
        changes=np.zeros(len(b));floating=np.zeros(len(b))
        for row in l.itertuples():
            i,j=int(row.entry),int(row.exit)
            tape=book[int(row.asset)]
            if row.asset>=7:
                paid=np.nansum(tape[i+1:j+1,8])*row.side*row.qty
                require(abs(paid-row.funding)<1e-7,'funding')
            changes[(j-first)//1440]+=row.net
            for day in range((i-first)//1440,(j-first)//1440):
                at=first+(day+1)*1440-1
                mark=tape[at,5]
                if r.plan=='hold':
                    while mark<=0:
                        at-=1;mark=tape[at,5]
                paid=np.nansum(tape[i+1:at+1,8])*row.side*row.qty if row.asset>=7 else 0.
                paid+=(row.commission+row.slippage+row.spread)*row.entry_price/(row.entry_price+row.exit_price)
                floating[day]+=row.side*row.qty*(mark-row.entry_price)-paid
        error=np.abs(1000+changes.cumsum()+floating-b.equity.to_numpy()).max()
        require(error<1e-6,'independent MTM '+name)
        checks.append(dict(scenario=name,max_error=error,trades=len(l),rejected=r.rejected))
    csv(pd.DataFrame(checks),'accounting_audit')
    mc=csvread('monte_carlo_summary')
    require(len(mc)==57 and mc.runs.eq(10000).all(),'bootstrap')
    h=(REPORT/'backtesting_dashboard.html').read_text(encoding='utf8')
    require('__DATA__' not in h and all(name in h for name in result.index),'dashboard consistency')
    # Reproduce legacy top-one bucket and deciles without using the report to set boundaries.
    source=Path('reports/calibration/full')
    legacy=pd.read_csv(source/'ev_deciles.csv')
    legacy=legacy.query("experiment=='primary' and symbol=='ALL' and variant=='spot_long' and model=='catboost' and method=='logistic'")
    coverage=[]
    for path in sorted((CAL/'spot_long/catboost').glob('*.parquet')):
        cuts=load(path.with_suffix('.json'))['cuts']['logistic']
        f=pd.read_parquet(path,columns=['data_quality_valid','net_return','logistic_expected_net_r'])
        a=f[f.data_quality_valid & np.isfinite(f.net_return)].logistic_expected_net_r.to_numpy()
        labels=(a[:,None]>=np.array(cuts[5:])).sum(1)
        counts=np.bincount(labels,minlength=10)
        np.testing.assert_array_equal(counts,legacy[legacy.fold==path.stem].sort_values('decile').n)
        s=pd.read_parquet(OUT/'scores/spot_long/catboost'/path.name)
        coverage.append(dict(fold=path.stem,old=len(a),old_coverage=(a>=cuts[3]).mean(),
                             new=len(s),replayed_coverage=s.logistic_top.mean(),threshold=cuts[3]))
    csv(pd.DataFrame(coverage),'coverage_drift')
    print('Verified',len(checks),'portfolios',len(ledger),'trades',sum(rejected.values()),'rejected',flush=True)
if __name__=='__main__':verify()
