"""Read-only diagnostics. Does not participate in the engine's trading path."""
import json,math,hashlib
from functools import lru_cache
from .lineage import ROOT,TF,BARS,graph

DAY=86400000
START=1796083200000
LOCK=1764547200000
SYMS='BTCUSDT ETHUSDT DOGEUSDT SHIBUSDT BNBUSDT XRPUSDT SOLUSDT'.split()
@lru_cache(maxsize=1)
def reference():
    p=ROOT/'data/live/checkpoints/models.json'
    data=p.read_bytes()
    if hashlib.sha256(data).hexdigest()!='e936f63af9beb4df2e2e7bcfbf8acb85493e023c18b622e9d1829d64428f54ba':
        raise ValueError('unverified reference')
    models=json.loads(data)['models']
    return models,graph(models)

def score_info(db,now):
    day=now//DAY*DAY
    start=max(START,day-30*DAY)
    rows=db.execute("select t,key,data from events where kind='predictions' and key like 'M3:%' and t>=? and t<?",(max(START,day-31*DAY),day))
    usable=0;first=None;invalid=0
    for t,key,data in rows:
        v=json.loads(data);value=v.get('expected_net_r')
        if key[3:] not in SYMS or not isinstance(value,(float,int)) or not math.isfinite(value) or v.get('decision_timestamp')!=t or v.get('version')!=reference()[0]['M3']['version']:
            invalid+=1;continue
        first=min(first,t) if first is not None else t
        usable+=int(t>=start)
    return dict(start=start,end=day,count=usable,required=500,invalid=invalid,prior_days=30,first=first,
        complete=first is not None and first<=day-30*DAY and usable>=500 and invalid==0)
def estimate(t,span,remaining):
    return (t//span+remaining)*span if remaining else t

def diagnose(db,now,st,loaded,accounts,only=None):
    def get(k):
        x=db.execute('select v from kv where k=?',(k,)).fetchone()
        return json.loads(x[0]) if x else {}
    ref,deps=reference()
    h=st.get('progress') or {}
    market=get('markets');rules=get('filters')
    exchange=now+st.get('offset_ms',0)
    scores=score_info(db,exchange)
    result={}
    for s in ([only] if only else SYMS):
        p=h.get(s,{})
        snap=get('features:'+s)
        vals=snap.get('values',{})
        last=int(vals.get('close_time') or -1)+1
        required=max(BARS,p.get('required',0))
        q=market.get(s,{})
        market_state='DISCONNECTED' if not st.get('connected') or now-st.get('heartbeat',0)>15000 else (
            'DATA_STALE' if not st.get('fresh') or st.get('missing') or not 0<=now-q.get('received',0)<=5000 or not 0<=exchange-q.get('event_time',0)<=15000 else 'READY')
        frames={}
        for tf,minutes in TF.items():
            count=p.get('counts',{}).get(tf,0)
            left=max(0,required-count)
            frames[tf]=dict(available=count,required=required,remaining=left,percent=round(min(100,100*count/required),3),estimate=estimate(last,minutes*60000,left) if last else None)
        eta=max((v['estimate'] or 0 for v in frames.values()),default=0) or None
        gated=[tf for tf,d in frames.items() if d['remaining']]
        feature_fresh=bool(last and 0<=exchange-last<920000 and p.get('fresh'))
        risks=vals.get('atr_14') and vals.get('close') and .0001<=1.5*vals['atr_14']/vals['close']<.5
        risk_ok=bool(risks and frames['15m']['available']>=97 and s in rules)
        models={}
        for k,j in ref.items():
            live=loaded.get(k,{})
            registered=bool(live.get('version')==j['version'] and live.get('columns')==j['columns'] and live.get('cutoff')==j['cutoff']<LOCK and live.get('status')=='SHADOW_ONLY')
            cal=bool(registered and live.get('calibration_end')==j['calibration_end']<1748736000000 and j['prior_rows']>0)
            absent=[c for c in j['columns'] if c not in vals]
            nulls=[c for c in j['columns'] if c in vals and vals[c] is None]
            early=[d['feature'] for d in deps if d[k] and d['source'] in frames and frames[d['source']]['available']<d['min_bars']]
            gated_inputs=[d['feature'] for d in deps if d[k] and (d['source'] in gated or (d['source']=='all' and gated))]
            reasons=[]
            if not registered:reasons.append('MODEL_UNAVAILABLE')
            if not cal:reasons.append('CALIBRATION')
            if absent or len(nulls)==len(j['columns']):reasons.append('SCHEMA')
            if not risks:reasons.append('ATR_RISK')
            if early:reasons.append('MINIMUM_HISTORY')
            if gated:reasons.append('GLOBAL_503')
            if not feature_fresh:reasons.append('FEATURE_STALE')
            if not p.get('ready'):reasons.append('ENGINE_GATE')
            if market_state!='READY':reasons.append(market_state)
            state=market_state if market_state!='READY' else 'BLOCKED' if not registered or not cal or absent or not risks or len(nulls)==len(j['columns']) else 'INSUFFICIENT_HISTORY' if early else 'WARMING_UP' if gated else 'BLOCKED' if reasons else 'SHADOW_ONLY'
            last_pred=db.execute("select max(t) from events where kind='predictions' and key=? and t>=?",(k+':'+s,START)).fetchone()[0]
            models[k]=dict(status=state,model_ready=registered,calibration_ready=cal,feature_ready=not gated and feature_fresh and p.get('ready',False) and not absent and not early,
                last_prediction=last_pred,columns=len(j['columns']),age_days=(exchange-j['cutoff'])//DAY,cutoff=j['cutoff'],freshness='MODEL_STALE' if exchange-j['cutoff']>180*DAY else 'SHADOW_ONLY',
                reasons=reasons,absent=absent,nulls=nulls,below_minimum=early,gated_inputs=gated_inputs,required=required,estimated_ms=eta)
        entries={}
        for entry,k in [('E1','M0'),('E3','M3')]:
            cut=(st.get('thresholds') or {}).get(k,{}).get('cut')
            valid=bool(isinstance(cut,(int,float)) and math.isfinite(cut) and (cut==ref[k]['threshold'] if k=='M0' else scores['complete']))
            when=eta
            if k=='M3' and not valid:
                first=scores['first'] or eta
                when=max(eta or 0,(math.ceil(first/DAY)+30)*DAY) if first else None
                if when and when<exchange:when=None
            m=models[k]
            status=m['status']
            if not valid and status in ('WARMING_UP','SHADOW_ONLY'):status='INSUFFICIENT_HISTORY' if k=='M3' else 'BLOCKED'
            entries[entry]=dict(model=k,status=status,threshold_ready=valid,cut=cut,estimated_ms=when,
                days_remaining=max(0,round((when-exchange)/DAY,3)) if when else None,reasons=m['reasons']+([] if valid else ['PRIOR_SCORES' if k=='M3' else 'CUT']))
        plans=[]
        for a in accounts:
            if not a:continue
            ok=risk_ok and not a['halt'] and a['cash']>0 and not a['pending'] and len(a['positions'])<3 and s not in a['positions'] and not any(v.get('unresolved') for v in a['positions'].values()) and exchange>=a['cooldown'].get(s,0)
            plans.append(dict(account=a['id'],policy=a['policy'],entry=a['entry'],risk_inputs=bool(ok),paper_candidate=bool(ok and entries[a['entry']]['status']=='SHADOW_ONLY' and st.get('stage')=='paper'),execution='BLOCKED' if not ok or entries[a['entry']]['status']!='SHADOW_ONLY' or st.get('stage')!='paper' else 'AWAIT_DECISION_AND_QUOTE'))
        exits={k:dict(atr_ready=bool(risks),filters=s in rules,cost_cap_ok=(bool(risks) and .0012*vals['close']/(2*vals['atr_14'])<=.15) if k=='P15' else None) for k in ['P00','P06','P10','P15']}
        result[s]=dict(market=market_state,quote_age_ms=now-q['received'] if q.get('received') else None,frames=frames,models=models,entries=entries,policies=exits,accounts=plans,last_feature_close=last or None)
    return dict(as_of=exchange,estimate_only=True,shadow_only=True,scores=scores,symbols=result,dependencies=deps)

