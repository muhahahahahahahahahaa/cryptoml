"""Restore the production double precision risk scalar before final comparison.
Training features remain float32. Re-derive risk using the actual indicator kernel.
"""
from .stream import segments
from .replay import *
from paperlab.features import aggregate
from analysis.data_quality import kernel
from paperlab.models import forecast,OUTPUT
def fix():
    models=json.loads((OUTPUT/'models.json').read_text())['models']
    for s in SYMS:
        data=pd.concat(list(segments(s,ms(DATES[-1])+32*DAY)),ignore_index=True)
        f=aggregate(data,15)
        del data
        rawcols=['open','high','low','close','volume','quote_asset_volume','taker_buy_volume']
        for date in DATES:
            for w in ('stream',*WINDOWS):
                path=CACHE/(date+s+str(w)+'.parquet')
                a=pd.read_parquet(path)
                b=f[f.close_time<ms(date)+32*DAY]
                if w!='stream':b=b[b.open_time>=ms(date)-w*240*MIN]
                assert np.all(np.diff(b.open_time)==15*MIN)
                ix=np.searchsorted(b.close_time.to_numpy(),a.t.to_numpy()-1)
                np.testing.assert_array_equal(b.close_time.to_numpy()[ix]+1,a.t.to_numpy())
                values=kernel(b[rawcols].to_numpy(float),np.ones(len(b),bool),np.arange(len(b))==0,np.zeros((80,12)),np.zeros(19))
                atr=values[ix,9]/a.anchor.to_numpy()
                np.testing.assert_array_equal(atr.astype('float32'),a.atr_14.to_numpy())
                risk=1.5*atr
                assert np.all((risk>=.0001)&(risk<.5))
                a['risk']=risk
                for m,j in models.items():
                    q=a[[m+'cal'+str(i) for i in range(3)]].to_numpy()
                    a[m]=forecast(q,risk[:,None]*np.array(j['payoff']),0,risk,1)['expected_net_r']
                save(a,path)
        print('risk verified',s,flush=True)
if __name__=='__main__':
    fix()
    from .sensitivity import stress
    from .compare import compare
    stress();compare()

