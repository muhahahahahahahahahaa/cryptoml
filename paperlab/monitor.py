import argparse
from .state import *
from backend.routes import paper_v1 as api
def verify():
    from .service import validated
    models=validated()
    with sqlite3.connect(api.FILE.as_uri()+'?mode=ro',uri=True) as db:
        if db.execute('PRAGMA quick_check').fetchone()!=('ok',):raise ValueError('sqlite integrity')
        for a,(e,p) in zip(accounts(db),PAIRS):
            expected=1000+a['realized']-sum(v['price']*v['qty']+v['entry_fee'] for v in a['positions'].values())
            if abs(expected-a['cash'])>1e-6 or (a['entry'],a['policy'])!=(e,p):raise ValueError('account')
        for s in SYMS:
            n,l,r=db.execute('SELECT count(*),min(t),max(t) FROM bars WHERE s=?',(s,)).fetchone()
            if not n or l<START or r-l!=(n-1)*MIN:raise ValueError(s+' gap')
            print(s,n,l,r)
        print('verified',list(models),get(db,'mode'),db.execute('SELECT kind,count(*) FROM events GROUP BY kind').fetchall())
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('command',nargs='?',default='status',choices='status markets accounts positions recommendations predictions trades rejections equity performance models stop verify missed'.split())
    parser.add_argument('--baseline',action='store_true')
    args=parser.parse_args()
    if args.baseline:api.FILE=HOME/'baseline/paper.sqlite'
    if args.command=='stop':(api.FILE.parent/'STOP').touch()
    elif args.command=='verify':verify()
    else:
        v=api.read(args.command)['data']
        if args.command=='status':
            v['models']={k:dict(age_days=(now()-j['cutoff'])//DAY,status=j['status']) for k,j in api.read('models')['data'].items()}
            v['accounts']=[{k:a[k] for k in ['id','cash','equity','daily_pnl','positions']} for a in api.read('accounts')['data']]
        print(json.dumps(v,indent=2))

