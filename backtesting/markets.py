from .config import *
import psutil

N=(LOCK-START)//M
OHLC=['open','high','low','close']

def files(s,kind):
    return sorted(p for p in Path('data/futures/processed',kind,s).glob('*/*.parquet')
                  if '2020-06'<=p.stem<'2025-12')

def read(paths,cols,clock):
    require(len(paths)>0,'empty sources')
    x=pd.concat([pd.read_parquet(p,columns=cols,filters=[(clock,'>=',START),(clock,'<',LOCK)]) for p in paths],ignore_index=True)
    require(x[clock].between(START,LOCK-1).all() and x[clock].diff().dropna().gt(0).all(),'bad clock')
    return x

def make(i):
    s=(SPOT+FUT)[i]
    path=OUT/'minutes'/f'{i}.npy'
    cp=path.with_suffix('.json')
    src=([Path('data/v2',k,s,'1m.parquet') for k in ('features','quality')] if i<7
         else sum([files(s,k) for k in ['klines','mark_price','funding']],[]))
    # Mixed-period spot files are never byte-scanned for fingerprints.
    sig=fingerprint([sha(Path(__file__)),[(str(p),p.stat().st_size,p.stat().st_mtime_ns) for p in src]])
    if cp.exists() and path.exists() and load(cp)['source']==sig and sha(path)==load(cp)['sha']:return
    z=np.zeros((N,9),float)
    cols=['open_time',*OHLC,'quote_asset_volume']
    if i<7:
        x=read(src[:1],cols,'open_time')
        valid=read(src[1:],['open_time','valid','incomplete'],'open_time')
        require(valid.open_time.equals(x.open_time),'spot key')
        x=x[valid.valid & ~valid.incomplete]
    else:
        x=read(files(s,'klines'),cols+['segment'],'open_time')
        x=x[x.segment>0]
    ix=(x.open_time.to_numpy()-START)//M
    require((x.open_time%M==0).all(),'minute clock')
    z[ix,:5]=x[cols[1:]].to_numpy(float)
    if i<7:
        z[:,5:8]=z[:,[3,1,2]]
    else:
        mark=read(files(s,'mark_price'),['open_time','close','high','low'],'open_time')
        z[(mark.open_time.to_numpy()-START)//M,5:8]=mark[['close','high','low']]
        events=read(files(s,'funding'),['event_time','funding_rate'],'event_time')
        events.to_csv(OUT/f'settlements{i}.csv',index=False)
        a=(events.event_time.to_numpy()-START)//M
        rate=events.funding_rate.to_numpy()
        z[a,8]=rate*np.where(z[a-1,5]>0,z[a-1,5],np.nan)
        # Flag a missing scheduled settlement when no observation has arrived for 12h.
        age=np.arange(N)-np.maximum.accumulate(np.where(np.isin(np.arange(N),a),np.arange(N),-1000))
        z[age>720,8]=np.nan
    def write(p):
        with p.open('wb') as f: np.save(f,z)
    atomic(path,write)
    save(cp,dict(source=sig,sha=sha(path),symbol=s,minutes=len(ix),missing=N-len(ix)))

def tapes():
    return [np.load(OUT/'minutes'/f'{i}.npy',mmap_mode='r') for i in range(14)]

if __name__=='__main__':
    setup()
    t=time.monotonic()
    for i in range(14):
        make(i);progress(i+1,14,t)
    print('peak',psutil.Process().memory_info().peak_wset)

