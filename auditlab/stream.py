"""Second reference: same 1m source and production Engine, from last genuine gap."""
from .replay import *
from paperlab.features import Gate
def segments(s,end):
    p=pq.ParquetFile('data/v2/features/'+s+'/1m.parquet')
    ids=[];left=end
    for i in reversed(range(p.num_row_groups)):
        stat=p.metadata.row_group(i).column(0).statistics
        if not stat or not stat.has_min_max:raise ValueError('bounds unknown')
        if stat.min>=end:continue
        if stat.max>=DEV:raise ValueError('mixed group')
        x=p.read_row_group(i,columns=RAW).to_pandas()
        x=x[x.open_time<end]
        if int(x.open_time.iloc[-1])+MIN!=left:break
        q=Gate(s,'1m',end).update(x)
        ix=np.flatnonzero(~q.valid.to_numpy())
        gap=np.flatnonzero(np.diff(x.open_time)!=MIN)
        first=max(ix[-1]+1 if len(ix) else 0,gap[-1]+1 if len(gap) else 0)
        if first<len(x):ids.append((i,first))
        left=int(x.open_time.iloc[0])
        if first:break
    for i,first in reversed(ids):
        x=p.read_row_group(i,columns=RAW).to_pandas().iloc[first:]
        yield x[x.open_time<end]
def run_full():
    models=registry()
    for s in SYMS:
        paths=[CACHE/(date+s+'stream.parquet') for date in DATES]
        if all(p.exists() for p in paths):continue
        t=ms(DATES[0]);end=ms(DATES[-1])+32*DAY
        eng=Engine(s);parts=[];first=None
        for x in segments(s,end):
            if first is None:first=int(x.open_time.iloc[0]);print('start',s,first,flush=True)
            f=eng.push(x,int(x.close_time.iloc[-1])+1)
            if len(f) and f.close_time.max()+1>=t:parts.append(f[f.close_time+1>=t])
        if first>t-750*240*MIN:raise ValueError('not enough continuous minutes')
        f=pd.concat(parts,ignore_index=True).set_index('close_time',drop=False)
        for date,path in zip(DATES,paths):
            orig=pd.read_parquet(CACHE/(date+s+'0.parquet'))
            cols=orig.columns[19:].tolist()
            a=transform(f.loc[orig.t-1])[cols].astype('float32').reset_index(drop=True)
            risk=1.5*a.atr_14.to_numpy(float)
            extra=orig.iloc[:,:19].copy()
            np.testing.assert_array_equal(extra.anchor,f.loc[orig.t-1].close)
            extra['risk']=risk
            for k,(m,j) in models.items():
                p,q,z=forward(m,j,a[j['columns']].to_numpy(np.float32,na_value=np.nan),risk)
                extra[k]=z['expected_net_r']
                for i in range(3):extra[k+'raw'+str(i)]=p[:,i];extra[k+'cal'+str(i)]=q[:,i]
            save(pd.concat([extra,a],axis=1),path)
            print(s,date,'source difference',int((~np.isclose(orig[cols],a,equal_nan=True,rtol=1e-9,atol=1e-11)).any(axis=1).sum()),flush=True)
if __name__=='__main__':run_full()

