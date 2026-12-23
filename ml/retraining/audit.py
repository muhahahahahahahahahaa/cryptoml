"""Independent V1 trade attribution with explicit missing categories."""
from .train import *
from backtesting.engine import gate,filters
from backtesting.config import START,M,OUT,FUT
from backtesting.markets import tapes
from functools import lru_cache

@lru_cache(None)
def tape(asset):
    x=tapes()[asset]
    med=pd.Series(x[14::15,4]).rolling(96,min_periods=96).median().shift().to_numpy()
    return x,med

def attribution(l,scale=1):
    l=l.reset_index(drop=True).copy()
    l['reason_missing']=''
    l['trend']='unknown'
    l['volatility']='unknown'
    for asset,idx in l.groupby('asset').indices.items():
        a=int(asset)
        z,med=tape(a)
        h=l.signal.to_numpy()[idx].astype(int)
        en=l.entry.to_numpy()[idx].astype(int)
        tick=filters()[a,0]
        np.testing.assert_allclose(l.entry_price.iloc[idx],np.ceil(z[en,0]/tick-1e-8)*tick,atol=1e-12)
        require((en>h).all() and (h%15==0).all(),'entry alignment')
        early=h<=1440
        old=z[np.maximum(0,h-1441),3]
        new=z[h-1,3]
        bad=(old<=0)|(new<=0)|~np.isfinite(old+new)
        missing=~np.isfinite(med[np.maximum(0,h//15-1)])
        why=np.select([early,bad&missing,bad,missing],['tape_start','price_and_liquidity','price_gap','liquidity_gap'],default='')
        ret=new/np.where(old>0,old,1)-1
        l.loc[idx,'reason_missing']=why
        l.loc[idx,'trend']=np.where(why!='','unknown',np.where(ret>.02,'bull',np.where(ret<-.02,'bear','sideways')))
        risk=l.planned_risk.to_numpy()[idx]
        l.loc[idx,'volatility']=np.where(why!='','unknown',np.where(risk>=.01,'high','low'))
    total=(l.entry_price+l.exit_price)*l.qty
    for col,rate in [('commission',.0004),('slippage',.0001),('spread',.0001)]:
        np.testing.assert_allclose(l[col],rate*scale*total,atol=1e-8)
    l['utc']=pd.to_datetime(START+l.signal*M,unit='ms',utc=True)
    l['symbol']=l.asset.map(dict(enumerate(SPOT+FUT)))
    return l

def audit():
    r=REPORT/'audit'
    base=DATA/'experiments/strategy_validation_v1/full/runs'
    require(gate()==load(OUT/'full/verified.json')['signature'],'inputs')
    frames=[]
    for k,n in zip('ABCD',[1271,971,542,177]):
        d=base/k
        require(sha(d/'ledger.parquet')==load(d/'complete.json')['hashes'][0],'ledger')
        l=attribution(pd.read_parquet(d/'ledger.parquet'))
        require(len(l)==n,'count')
        frames.append(l.assign(plan=k))
    a=pd.concat(frames)
    a['reason_missing']=a.reason_missing.replace('','classified')
    csv(a[a.trend=='unknown'],r/'unknown_trades.csv')
    summary=a.groupby(['plan','reason_missing']).size().reset_index(name='count')
    csv(summary,r/'regime_audit.csv')
    print(summary.to_string(index=False))
if __name__=='__main__':audit()
