"""Publication from verified portfolio ledgers."""
from .engine import *
from .metrics import performance,bootstrap,concentration
from .dashboard import dashboard

def records(df):
    return json.loads(df.to_json(orient='records',double_precision=9))

def replay(tape,row):
    a=int(row.entry);b=int(row.exit)
    step=max(1,(b-a+1)//100)
    candles=[]
    for k in range(a,b+1,step):
        z=tape[k:min(b+1,k+step),:4]
        candles.append([float(z[0,0]),float(z[:,1].max()),float(z[:,2].min()),float(z[-1,3])])
    return candles

def publish():
    start=time.monotonic()
    root=OUT/'full'
    verification=load(root/'verified.json')
    require(verification['signature']==gate(),'verification')
    tables={k:[] for k in ['monthly_returns','yearly_returns','symbol_performance','concentration_analysis',
                            'monte_carlo_summary','regimes','cluster_diagnostics','backtest_resources']}
    equities=[];trades=[];summary=[];ui={}
    rej=REPORT/'rejected_signals.csv'
    tmp=rej.with_suffix('.csv.tmp')
    book=tapes()
    jobs=list(scenarios(False))
    for i,(plan,method,test,c) in enumerate(jobs):
        name=f'{plan}_{method}_{test}'
        d=root/name
        cp=load(d/'checkpoint.json')
        require(cp==verification['results'][i],'checkpoint')
        for j,k in enumerate(['trades','equity','rejects']):
            require(sha(d/(k+'.parquet'))==cp['sha'][j],'file altered')
        l,b,r=[pd.read_parquet(d/(k+'.parquet')) for k in ['trades','equity','rejects']]
        reconcile(b,l,c,cp['first'])
        for df in [l,r]:
            df['symbol']=df.asset.astype(int).map(dict(enumerate(SPOT+FUT)))
            df['market']=np.where(df.asset<7,'spot','usdm')
            df['signal_ms']=START+df.signal.astype('int64')*M
            df['scenario']=name
        r['reason']=r.code.map(dict(enumerate(REASONS)))
        r['decision']='NO_TRADE'
        r.to_csv(tmp,mode='w' if i==0 else 'a',index=False,header=i==0)
        l['exit_type']=l.reason.map(dict(enumerate(EXITS)))
        l['entry_ms']=START+l.entry*M
        l['exit_minute_ms']=START+l.exit*M
        l['realized_r']=l.net/l.initial_risk
        b['scenario']=name
        stats,month,year=performance(b,l,c,cp['first'],cp)
        summary.append(dict(scenario=name,plan=plan,method=method,test=test,**stats))
        trades.append(l);equities.append(b)
        def add(key,df):
            tables[key].append(df.assign(scenario=name))
        add('monthly_returns',month);add('yearly_returns',year)
        add('backtest_resources',pd.DataFrame([dict(seconds=cp['seconds'],peak_bytes=cp['peak'],
            parquet_bytes=sum(p.stat().st_size for p in d.glob('*.parquet')))]))
        if len(l):
            add('concentration_analysis',pd.DataFrame(concentration(l)))
            for key,by in [('symbol_performance',['symbol','market','side']),('regimes',['regime','volatility','fold'])]:
                add(key,l.assign(volatility=np.where(l.planned_risk>=.01,'high','low')).groupby(by,as_index=False).net.agg(['size','sum','mean']))
        signals=pd.concat([l.signal,r.signal]).value_counts()
        add('cluster_diagnostics',pd.DataFrame([dict(signals=signals.sum(),multi_time=(signals>1).sum(),
            max_cluster=signals.max(),conflicts=(r.code==2).sum(),cooldown=(r.code==4).sum(),liquidity=(r.code==14).sum())]))
        mc=[];hist=[]
        if test=='base':
            for block in (1,7,28):
                row,(counts,edges)=bootstrap(b.daily_return.to_numpy(),block)
                mc.append(row)
                if block==7:hist=counts.tolist()
            add('monte_carlo_summary',pd.DataFrame(mc))
        sample=l.iloc[np.linspace(0,len(l)-1,min(24,len(l)),dtype=int)]
        play=[]
        for z in records(sample):
            play.append(dict(z,candles=replay(book[int(z['asset'])],pd.Series(z))))
        ui[name]=dict(dates=b.date.dt.strftime('%Y-%m-%d').tolist(),equity=b.equity.round(4).tolist(),
            dd=b.drawdown.round(6).tolist(),exposure=b.exposure_time.round(5).tolist(),
            monthly=records(month),yearly=records(year),trades=play,mc=mc,hist=hist,
            reasons=r.reason.value_counts().to_dict(),side=l.groupby('side').net.sum().to_dict(),
            symbol=l.groupby('symbol').net.sum().to_dict(),remove=concentration(l))
        progress(i+1,len(jobs),start)
    os.replace(tmp,rej)
    result=pd.DataFrame(summary)
    for name,frames in tables.items():csv(pd.concat(frames,ignore_index=True),name)
    csv(result,'portfolio_summary')
    csv(result[result.test=='base'].sort_values('total_return',ascending=False),'strategy_leaderboard')
    csv(result[result.plan.isin(['A','D','combined'])],'risk_sensitivity')
    for k,prefix in [('cost_stress_test','cost'),('latency_stress_test','delay')]:
        csv(result[result.plan.isin(['A','D','combined'])&((result.test=='base')|result.test.str.startswith(prefix))],k)
    csv(result[['scenario','max_drawdown','daily_max_drawdown','drawdown_days','recovery_days','worst_day','worst_month']],'drawdown_statistics')
    parquet(pd.concat(equities,ignore_index=True),REPORT/'portfolio_equity.parquet')
    parquet(pd.concat(trades,ignore_index=True),REPORT/'trade_ledger.parquet')
    audit=pd.read_csv(REPORT/'ev_audit.csv')
    a=audit[(audit.symbol=='ALL')&(audit.volatility=='all')].groupby('method').mean(numeric_only=True)
    dashboard(ui,records(result),records(a.reset_index()))
    save(root/'reports.json',dict(seconds=time.monotonic()-start,peak=psutil.Process().memory_info().peak_wset))
    print('Published',len(result),flush=True)
if __name__=='__main__':publish()

