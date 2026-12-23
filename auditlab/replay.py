"""Development-only cold starts. Never imports service.run or opens the live DB."""
from pathlib import Path
import json,os
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from paperlab.features import RAW,Engine,transform
from paperlab.models import registry,forward,DEV,DATA
from paperlab.state import SYMS,MIN,DAY
OUT=Path('reports/live_readiness_audit')
CACHE=OUT/'runs'
WINDOWS=(100,125,150,200,250,300,400,503,750)
DATES=('2025-07-01','2025-09-26')
def ms(s):return int(pd.Timestamp(s,tz='UTC').timestamp()*1000)
def raw(s,start,end):
    if end>DEV:raise ValueError('lock')
    p=pq.ParquetFile('data/v2/features/'+s+'/1m.parquet')
    ids=[]
    for i in range(p.num_row_groups):
        stat=p.metadata.row_group(i).column(0).statistics
        if stat and stat.has_min_max and start<=stat.max<DEV and stat.min<end:ids.append(i)
    x=p.read_row_groups(ids,columns=RAW).to_pandas()
    x=x[(x.open_time>=start)&(x.open_time<end)].reset_index(drop=True)
    if len(x)!=(end-start)//MIN or not (np.diff(x.open_time)==MIN).all():raise ValueError('minute gap '+s)
    return x
def full(s,cols,times):
    j=json.loads((DATA/'spot_long/v1'/(s+'.json')).read_text())
    p=pq.ParquetFile(DATA/j['targets'])
    if any(p.metadata.row_group(i).column(p.schema.names.index('decision_time')).statistics.max>=DEV for i in range(p.num_row_groups)):raise ValueError('development only')
    t=p.read(columns=['decision_time']).column(0).to_numpy()
    q=pq.ParquetFile(DATA/j['features'])
    if len(t)+16!=q.metadata.num_rows or t[-1]+16*900000>=DEV or np.any(np.diff(t)<=0):raise ValueError('alignment')
    ix=t.searchsorted(times)
    np.testing.assert_array_equal(t[ix],times)
    return q.read(columns=cols).to_pandas().iloc[ix].reset_index(drop=True)
def save(x,path):
    tmp=path.with_suffix('.tmp');x.to_parquet(tmp,index=False,compression='zstd');os.replace(tmp,path)
def run():
    models=registry()
    CACHE.mkdir(exist_ok=True)
    cols=list(dict.fromkeys(c for _,j in models.values() for c in j['columns']))
    for date in DATES:
        t=ms(date);end=t+32*DAY
        times=np.arange(t,end,15*MIN)
        for s in SYMS:
            dest=CACHE/(date+s)
            if all(Path(str(dest)+str(w)+'.parquet').exists() for w in (0,*WINDOWS)):continue
            start=t-750*240*MIN
            minute=raw(s,start,end)
            for w in (0,*WINDOWS):
                path=Path(str(dest)+str(w)+'.parquet')
                if path.exists():continue
                if w:
                    eng=Engine(s)
                    f=eng.push(minute.iloc[(750-w)*240:],end)
                    f=f[f.close_time.isin(times-1)].reset_index(drop=True)
                    np.testing.assert_array_equal(f.close_time+1,times)
                    a=transform(f)[cols].astype('float32')
                else:a=full(s,cols,times).astype('float32')
                risk=1.5*a.atr_14.to_numpy(float)
                extra=dict(t=times,risk=risk,anchor=minute.close.to_numpy()[(times-start)//MIN-1],
                    entry=minute.open.to_numpy()[(times-start)//MIN+1],liquid=minute.quote_asset_volume.to_numpy()[(times-start)//MIN])
                for k,(m,j) in models.items():
                    x=a[j['columns']].to_numpy(np.float32,na_value=np.nan)
                    valid=(risk>=.0001)&(risk<.5)&np.isfinite(x).any(1)
                    p,q,z=forward(m,j,x,np.where(valid,risk,.01))
                    extra[k]=np.where(valid,z['expected_net_r'],np.nan)
                    for i in range(3):
                        extra[k+'raw'+str(i)]=p[:,i];extra[k+'cal'+str(i)]=q[:,i]
                save(pd.concat([pd.DataFrame(extra),a],axis=1),path)
                print(date,s,w,len(a),flush=True)
if __name__=='__main__':run()

