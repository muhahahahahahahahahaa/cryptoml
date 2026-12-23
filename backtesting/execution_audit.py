"""Independent development sample reconstruction from prices, no simulator dependency."""
from .markets import *

def reconstruct(z,j,side,close,atr,events):
    e=z[j,0]
    sl=close-side*1.5*atr
    tp=e+side*2*abs(e-sl)
    for k in range(j,j+240):
        o,h,l,c=z[k,:4]
        require(o>0,'gap inside resolved label')
        up,down=(h,l) if side==1 else (l,h)
        t=START+k*M
        if side*(o-tp)>=0: price,y=o,0
        elif side*(o-sl)<=0: price,y=o,1
        elif side*(up-tp)>=0:
            require(side*(down-sl)>0,'ambiguous')
            price,y,t=tp,0,t+M-1
        elif side*(down-sl)<=0: price,y,t=sl,1,t+M-1
        elif k==j+239: price,y,t=c,2,t+M-1
        else: continue
        break
    gross=side*(price/e-1)
    funding=0.
    if events is not None:
        ts,rate=events
        a,b=ts.searchsorted([START+j*M,t],side='right')
        funding=side*np.sum(rate[a:b]*z[(ts[a:b]-START)//M-1,5])/e
    net=gross-.0006*(1+price/e)-funding
    return y,t,gross,net,net*e/abs(e-sl)

def verify():
    ts=tapes()
    rows=[]
    for i,s in enumerate(SPOT+FUT):
        root=Path('data/v2' if i<7 else 'data/futures/v2')
        f=pd.read_parquet(root/'features'/s/'15m.parquet',columns=['close_time','close','atr_14'],filters=[('close_time','>=',START-1),('close_time','<',LOCK)]).set_index('close_time')
        events=None
        if i>=7:
            ev=pd.read_csv(OUT/f'settlements{i}.csv')
            events=ev.event_time.to_numpy(),ev.funding_rate.to_numpy()
        for v in (['spot_long'] if i<7 else ['futures_technical_long','futures_technical_short']):
            side=1 if v.endswith('long') else -1
            for path in sorted((CAL/v/'catboost').glob('*.parquet')):
                a=pd.read_parquet(path,columns='decision_time label_end_time risk y gross_return net_return net_r_multiple'.split(),filters=[('symbol','=',s)])
                if not len(a):continue
                for r in a.iloc[np.linspace(0,len(a)-1,min(12,len(a)),dtype=int)].itertuples():
                    b=f.loc[r.decision_time-1]
                    np.testing.assert_allclose(1.5*b.atr_14/b.close,r.risk)
                    j=(r.decision_time-START)//M+1
                    y,t,g,n,u=reconstruct(ts[i],j,side,b.close,b.atr_14,events)
                    require(y==r.y and t==r.label_end_time,'class or timestamp')
                    np.testing.assert_allclose(g,r.gross_return,atol=1e-10)
                    if np.isfinite(r.net_return):
                        np.testing.assert_allclose([n,u],[r.net_return,r.net_r_multiple],atol=1e-9)
                    rows.append([s,v,path.stem,r.decision_time,y,g,n,u,np.isfinite(r.net_return)])
        print(s,len(rows),flush=True)
    csv(pd.DataFrame(rows,columns='symbol variant fold decision_time y gross net realized_r net_available'.split()),'execution_audit')

if __name__=='__main__':verify()
