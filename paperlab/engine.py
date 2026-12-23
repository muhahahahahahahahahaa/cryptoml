"""Forward decisions and restart-safe virtual positions."""
from .paper import *
from .features import Engine,COLUMNS,pd
from .models import infer
STEP=15*MIN

def lookback(e,models):
    base=[1]*10+[20,20,15,26,34,34,20,20,20,14,20,1,28,14,16,50,100,200,10,10,9,26,52,78,15,20,20,1,2,6,1,1,1,21,1,1,200,14,21]
    periods=dict(zip(COLUMNS,base))
    periods.update(zip(COLUMNS[238:],[1,6,21,20,1,21,21,21,1,1,51,21,51,21,21,3,2,101,21,1,21,21,21,21,1,10,2,21]))
    out={}
    for i,k in enumerate(COLUMNS):
        tf,name=k[2:].split('_',1) if k.startswith('tf') else ('15m',k)
        n=periods.get(name)
        if 49<=i<74:n=([1]*4+[6]*4+[7]*4+[8]*4+[7]*4+[1]*3+[8]*2)[i-49]
        if i in (244,245,258,259):n=None
        if i in range(196,226):n=200
        if i in range(226,238):n=96
        if k.startswith('mtf_'):tf='4h'
        out[k]=dict(tf=tf,available=e.count[tf],window=n or 503,models=[m for m,(_,j) in models.items() if k in j['columns']],
            stateful=n is None or 196<=i<226,non_null_required=False)
    return out

def missed(db,t):
    last=get(db,'through',get(db,'start')//STEP*STEP)
    while last+STEP<t-20000:
        last+=STEP
        event(db,'missed','batch',last,dict(decision=last,symbols=SYMS,reason='offline or incomplete batch'))
    put(db,'through',last)

def recover_positions(db,a,t,rules):
    for s,r in list(a['pending'].items()):
        if t>r['entry_valid_until']:
            reject(db,a,s,t,'offline expiration');del a['pending'][s]
    for s,p in list(a['positions'].items()):
        if p['unresolved']:continue
        if a['mode']=='observed':
            p.update(unresolved=True,issue='bid path unavailable during disconnect')
            continue
        left=p['last']//MIN*MIN
        end=t//MIN*MIN
        rows=bars(db,s,left,end)
        if len(rows)*MIN!=end-left:
            p.update(unresolved=True,issue='missing closed bar');continue
        for row in rows:
            settle(db,a,s,row,rules[s],True)
            if s not in a['positions'] or p['unresolved']:break
    put(db,'account'+str(a['id']),a)

def settle(db,a,s,row,rule,recovery=False):
    p=a['positions'][s];t=row['close_time']+1
    if p['unresolved'] or t<=p['last']:return
    if row['open_time']!=p['last']//MIN*MIN:
        p.update(unresolved=True,issue='minute gap');return
    p.update(mark=row['close'],last=t)
    why=(row['open'],p['closing']) if 'closing' in p else minute_exit(p,row)
    if why:close(db,a,s,t,*why,row['quote_asset_volume']*RULE['participation']/why[0],0,rule,recovery)
    mark(a,t)

def execute(db,ac,s,q,row,rule,t,liquid):
    for a in ac:
        observed=a['mode']=='observed'
        if s in a['positions']:
            if observed and 'update' in q and 0<=t-q['time']<=3000:
                quote_exit(db,a,s,t,q,rule)
            elif not observed and row:settle(db,a,s,row,rule)
            put(db,'account'+str(a['id']),a)
        if s in a['pending']:
            r=a['pending'][s];start=r['decision_timestamp']+MIN
            if t>r['entry_valid_until']:reject(db,a,s,t,'expired')
            elif not q.get('allow_entry',True):continue
            elif observed and 'update' in q or not observed and q.get('minute')==start:
                if not fill(db,a,s,r,q,rule,liquid,t):continue
            else:continue
            del a['pending'][s]
            put(db,'account'+str(a['id']),a)

class Live:
    def __init__(self,models,stage):
        self.models=models;self.stage=stage
        self.engines={s:Engine(s) for s in SYMS} if stage!='collect' else {}
        self.frames={};self.progress={}
    def update(self,db,end):
        for s,e in self.engines.items():
            start=e.last+MIN if e.last else max(START,end-120*DAY)
            if start>=end:continue
            rows=bars(db,s,start,end)
            if not rows:continue
            f=e.push(pd.DataFrame(rows),end)
            self.progress[s]=dict(counts=e.count,ready=e.ready(),fresh=e.fresh(),required=503)
            if f.empty:continue
            self.frames[s]=f.tail(1)
            data=json.loads(f.tail(1).to_json(orient='records',double_precision=15))[0]
            snap=dict(symbol=s,values=data,progress=self.progress[s],lookback=lookback(e,self.models))
            put(db,'features:'+s,snap)
            event(db,'features',s,data['close_time']+1,dict(symbol=s,**data))
        put(db,'progress',self.progress)
    def decide(self,db,ac,t,quotes,rules,latest,offset,initial=False):
        if not initial and t<=get(db,'through',0):return
        result=[];pred={};cuts={};stats={}
        for m,pair in self.models.items():
            day=t//DAY*DAY
            hist=[(u,json.loads(v)['expected_net_r']) for u,v in db.execute(
                "SELECT t,data FROM events WHERE kind='predictions' AND key LIKE ? AND t>=? AND t<?",(m+':%',day-31*DAY,day))]
            cut,scores=threshold(hist,t)
            cuts[m]=pair[1]['threshold'] if m=='M0' else cut
            stats[m]=dict(cut=cuts[m],scores=sum(u>=day-30*DAY for u,v in hist),prior_days=30,minimum=500)
            for s,e in self.engines.items():
                if initial or not e.ready() or s not in self.frames:continue
                f=self.frames[s]
                if int(f.close_time.iloc[-1])+1!=t:continue
                if not np.isfinite(f.atr_14.iloc[-1]) or not .0001<=1.5*f.atr_14.iloc[-1]/f.close.iloc[-1]<.5:continue
                v=infer(pair,f)
                v['estimated_cost']=v['expected_commission']+v['expected_spread']+v['expected_slippage']
                v.update(reference=float(f.close.iloc[-1]),symbol=s,decision_timestamp=t,predicted_at=now()+offset,
                    feature_quality='READY',historical_ev_percentile=float(np.mean(np.asarray(scores)<=v['expected_net_r'])) if scores else None)
                pred[m,s]=v
        if not initial and now()+offset>t+20000:
            missed(db,now()+offset);return
        for (m,s),v in pred.items():
            if not event(db,'predictions',m+':'+s,t,v):raise ValueError('duplicate inference')
            put(db,'last_inference',v['predicted_at'])
        for a in ac:
            m=CFG['entries'][a['entry']][0];j=self.models[m][1]
            for s in sorted(SYMS,key=lambda s:-pred.get((m,s),{}).get('expected_net_r',-1e9)):
                x=pred.get((m,s));q=quotes.get(s,{})
                state='WARMING_UP'
                if not initial and self.engines[s].ready() and not x:state='BLOCKED'
                if x and cuts[m] is not None:
                    state='NO_TRADE' if x['expected_net_r']<cuts[m] else 'LONG'
                    if not (0<=now()-q.get('received',0)<=5000 and 0<=now()+offset-q.get('event_time',0)<=15000):state='STALE'
                r=recommendation(a,s,t,state,j,x)
                if x:
                    r['feature_quality']='READY'
                    if state=='WARMING_UP':r['rejection_reason']='30 prior UTC days and 500 eligible M3 observations required'
                if state=='NO_TRADE':r['rejection_reason']='below EV threshold'
                if state=='LONG':
                    values,why=plan(db,a,s,r,q,rules[s],latest[s]['quote_asset_volume'],now()+offset,t)
                    r.update(values);r['rejection_reason']=why or None
                    if why:
                        r['decision']='BLOCKED';reject(db,a,s,t,why)
                    elif self.stage=='paper':
                        a['pending'][s]=r;put(db,'last_signal',t)
                if not initial:event(db,'signals',r['signal_id'],t,r)
                result.append(r)
            put(db,'account'+str(a['id']),a)
        put(db,'recommendations',result);put(db,'thresholds',stats)
        if not initial:put(db,'through',t)

