"""One writer. Model and execution checkpoints are immutable within a protocol."""
import subprocess
from .train import *

def audit_models(scope):
    root=ROOT/scope
    config=load(root/'protocol.json')
    stamp=load(root/'trained.json')['signature']
    require(stamp==config['signature'] and config['plan']==PLAN,'version')
    records=[]
    for k,f in jobs(scope):
        d=root/k/f[0]
        require(verified(d,fingerprint([stamp,scope,k,f])),'checkpoint')
        j=load(d/'manifest.json')
        require(j['max_train_end']<j['start']<j['end']<=CFG.lock,'lock')
        records.append({a:b for a,b in j.items() if not isinstance(b,(dict,list))})
    return pd.DataFrame(records)
def publish(scope,verify=False):
    from .score import score
    from .portfolio import replay,inference
    from threadpoolctl import threadpool_limits
    root=ROOT/scope;r=REPORT/scope
    t=time.monotonic()
    records=audit_models(scope)
    csv(records,r/'leakage_audit.csv')
    with threadpool_limits(1):
        if not verify:score(scope)
        replay(scope,verify)
        if scope=='full':
            inference()
            from .dashboard import build
            build()
            from .findings import write
            write()
    resources=records[['model','fold','seconds','peak_mib']].copy()
    resources.loc[len(resources)]=['reports','all',time.monotonic()-t,psutil.Process().memory_info().peak_wset/2**20]
    resources['disk_bytes']=sum(p.stat().st_size for p in root.rglob('*') if p.is_file())
    csv(resources,r/'resource_usage.csv')
    board=pd.read_csv(r/'portfolio_comparison.csv')
    require(len(board)==(227 if scope=='full' else 8),'policy count')
    require((board.signals==board.trades+board.rejected).all() and board.error.abs().max()<1e-5,'portfolio')
    months=pd.read_csv(r/'monthly_trade_counts.csv')
    a=months.groupby(['model','policy']).trades.sum().sort_index()
    b=board[(board.latency==1)&(board.cost_scale==1)].set_index(['model','policy']).trades.sort_index()
    require(a.equals(b),'month mismatch')
    hashes={str(p.relative_to(r)):sha(p) for p in r.iterdir() if p.suffix in ['.csv','.md','.html']}
    pred={str(p.relative_to(root)):sha(p) for p in (root/'scores').rglob('*.parquet')}
    save(root/'published.json',dict(reports=hashes,scores=pred,models=len(records),portfolios=len(board)))
    print('Published',scope,len(board),'portfolios',flush=True)

def verify_all(scope):
    root=ROOT/scope;r=REPORT/scope
    config=load(root/'protocol.json')
    require(signature(source_check(),config['threads'])==config['signature'],'source')
    j=load(root/'published.json')
    for base,group in [(r,'reports'),(root,'scores')]:
        for f,digest in j[group].items():require(sha(base/f)==digest,'hash '+f)
    audit_models(scope)
    from backtesting.engine import reconcile,gate
    from backtesting.config import Risk,OUT
    require(gate()==load(OUT/'full/verified.json')['signature'],'upstream')
    board=pd.read_csv(r/'portfolio_comparison.csv')
    require(len(board)==j['portfolios'],'count')
    for a in board.itertuples():
        d=root/'runs'/f'{a.model}_{a.policy}_{a.cost_scale:g}_{a.latency}'
        files=[d/(key+'.parquet') for key in ('ledger','daily','rejected')]
        require([sha(p) for p in files]==load(d/'complete.json')['hashes'],'execution files')
        l,b,no=map(pd.read_parquet,files)
        require(len(l)+len(no)==a.signals and len(l)==a.trades,'ledger')
        reconcile(b,l,Risk(costs=a.cost_scale,latency=a.latency),0)
    print('Verified',scope,flush=True)

def run():
    cmd=sys.argv[1]
    n=int(sys.argv[2]) if len(sys.argv)>2 else 4
    def child(module,*args):
        subprocess.run([sys.executable,'-B','-u','-m','ml.retraining.'+module,*args],check=True)
    if cmd=='pilot':
        child('train','pilot',str(n))
        publish('pilot')
    elif cmd=='full':
        require(load(ROOT/'pilot/published.json')['portfolios']==8,'verified pilot required')
        child('train','full',str(n))
        publish('full')
    elif cmd=='reports':publish('full')
    elif cmd=='pilot-reports':publish('pilot')
    elif cmd=='verify':verify_all('full')
    else:raise ValueError(cmd)
if __name__=='__main__':run()
