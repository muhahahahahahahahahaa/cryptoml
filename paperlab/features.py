"""One stream per symbol. Only completed UTC minutes enter the V2 pipeline."""
import numpy as np
import pandas as pd
from analysis.data_quality import Gate,Pipeline,RAW
from analysis.chart_patterns import ChartStream
from analysis.multi_timeframe import MTFStream,Feed,HIGHER,SOURCE
from analysis.advanced_volume import minute_index,VolumeStream
from ml.feature_registry import NAMES,SCHEMA,transform

M=60000
SPAN={'15m':15,'30m':30,'1h':60,'4h':240}
COLUMNS=NAMES[:266]
def aggregate(f,n):
    k=f.open_time//(n*M)
    agg=dict(open_time='first',open='first',high='max',low='min',close='last',volume='sum',
        close_time='last',quote_asset_volume='sum',number_of_trades='sum',taker_buy_volume='sum')
    g=f.groupby(k,sort=True)
    b=g.agg(agg)
    return b[(g.size()==n)&(b.close_time-b.open_time==n*M-1)].reset_index(drop=True)

class Engine:
    def __init__(self,s):
        self.s=s
        self.count={k:0 for k in SPAN}
        self.tail=None
        self.last=None
        self.context={}
        self.pipe={k:Pipeline(s,k,10**15) for k in SPAN}
        self.chart=ChartStream(s,'15m',as_of_ms=10**15)
        self.volume=VolumeStream(s,'15m')
        self.mtf=MTFStream(s,{},as_of_ms=10**15)
        self.audit=None
    def push(self,rows,now):
        f=rows[RAW].copy().reset_index(drop=True)
        if not len(f):return pd.DataFrame()
        if (f.close_time>=now).any() or not np.all(np.diff(f.open_time)>0):raise ValueError('open or unordered minute')
        if self.last is not None:
            if f.open_time.iloc[0]<=self.last:raise ValueError('duplicate minute')
            if f.open_time.iloc[0]!=self.last+M:self.__init__(self.s)
        if not Gate(self.s,'1m',now).update(f).valid.all():raise ValueError('invalid minute')
        cuts=np.flatnonzero(np.diff(f.open_time)!=M)+1
        if len(cuts):
            pieces=[self.push(f.iloc[a:b],now) for a,b in zip(np.r_[0,cuts],np.r_[cuts,len(f)])]
            return pd.concat([p for p in pieces if len(p)],ignore_index=True) if any(map(len,pieces)) else pd.DataFrame()
        first=f.open_time.iloc[0]
        self.last=int(f.open_time.iloc[-1])
        if self.tail is not None:f=pd.concat([self.tail,f],ignore_index=True)
        self.tail=f.tail(1440).copy()
        q1=Gate(self.s,'1m',now).update(f)
        for tf in [*HIGHER,'15m']:
            bars=aggregate(f,SPAN[tf])
            bars=bars[bars.close_time>=first].reset_index(drop=True)
            if not len(bars):continue
            pipe=self.pipe[tf]
            pipe.gate.cutoff=now
            # Monotonicity already enforced. Retain only the latest duplicate lookup.
            pipe.gate.seen=pipe.gate.seen[-1:]
            pipe.gate.buckets=pipe.gate.buckets[-1:]
            x,q=pipe.update(bars)
            if not q.valid.all():raise ValueError('invalid aggregate')
            self.count[tf]+=len(x)
            if tf!='15m':
                ctx=x[SOURCE]
                if tf in self.context:ctx=pd.concat([self.context[tf],ctx],ignore_index=True)
                self.mtf.set_sources({tf:Feed(self.s,tf,ctx)})
                self.context[tf]=ctx.tail(2).copy()
                continue
            flags,_=self.chart.update(x)
            mtf,log=self.mtf.update(Feed(self.s,tf,x))
            self.audit=log.iloc[-1].to_dict()
            vol,_=self.volume.update(x,q,minute_index(f,q1))
            out=pd.concat([mtf,flags,vol],axis=1)
            if list(out)!=COLUMNS:raise ValueError('research schema mismatch')
            return out.astype({k:('Int64' if SCHEMA[k]=='int64' and k not in RAW else {'double':'float64','int64':'int64','int8':'Int8','int32':'Int32','int16':'Int16'}[SCHEMA[k]]) for k in COLUMNS})
        return pd.DataFrame()
    def fresh(self):
        if self.audit is None:return False
        d=self.audit['decision_ms']
        return all(pd.notna(self.audit['tf'+k+'_end_ms']) and self.audit['tf'+k+'_end_ms']==d//(M*SPAN[k])*(M*SPAN[k]) for k in HIGHER)
    def ready(self):
        return self.fresh() and all(v>=503 for v in self.count.values())

def replay():
    import pyarrow.parquet as pq
    from pathlib import Path
    src=pq.ParquetFile('data/v2/features/BTCUSDT/1m.parquet')
    chunks=[]
    for i in (0,1):
        s=src.metadata.row_group(i).column(0).statistics
        if not s or not s.has_min_max or s.max+M>=1764547200000:raise ValueError('lock')
        chunks.append(src.read_row_group(i,columns=RAW).to_pandas())
    f=pd.concat(chunks,ignore_index=True)
    # Use the longest clean contiguous development block.
    good=Gate('BTCUSDT','1m',1764547200000).update(f)
    f=f[good.segment==good.segment[good.valid].value_counts().idxmax()].reset_index(drop=True)
    f=f.iloc[:60000]
    t=int(f.close_time.max())+1
    expected=Engine('BTCUSDT').push(f,t)
    eng=Engine('BTCUSDT')
    parts=[eng.push(f.iloc[i:i+3929],int(f.close_time.iloc[min(i+3929,len(f))-1])+1) for i in range(0,len(f),3929)]
    actual=pd.concat(parts,ignore_index=True)
    pd.testing.assert_frame_equal(expected,actual,rtol=1e-9,atol=1e-11)
    if len(actual)<200 or not eng.fresh():raise ValueError('replay insufficient')
    return dict(minutes=len(f),rows=len(actual),columns=len(actual.columns),end=t)
if __name__=='__main__':
    from .models import OUTPUT,code,save
    result=dict(**replay(),code=code())
    save(OUTPUT/'parity.json',result)
    print(result)

