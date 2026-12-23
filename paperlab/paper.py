"""Virtual cash accounting only. No network functions."""
from .state import *
from functools import lru_cache
import numpy as np
from backtesting.execution import size
from backtesting.config import Risk
from dataclasses import asdict
CFG=config()
RULE=CFG['controls']
if RULE!=asdict(Risk()):raise ValueError('risk manifest mismatch')
def floor(v,step):return math.floor(v/step+1e-9)*step
def ceil(v,step):return math.ceil(v/step-1e-9)*step
def threshold(history,t):
    day=t//DAY*DAY
    if not history or min(x[0] for x in history)>day-30*DAY:return None,None
    scores=[x[1] for x in history if day-30*DAY<=x[0]<day]
    if len(scores)<500:return None,None
    return float(np.quantile(scores,.995)),scores
def mark(a,t):
    prev=a['equity']
    if a['day']!=t//DAY:
        a.update(day=t//DAY,opening=prev,halt=False)
    value=a['cash']+sum(p['qty']*p['mark'] for p in a['positions'].values())
    a['peak']=max(a['peak'],value)
    a.update(equity=value,daily_pnl=value-a['opening'],drawdown=1-value/a['peak'])
    a['max_dd']=max(a['max_dd'],a['drawdown'])
    a['halt']=a['halt'] or value<=a['opening']*(1-RULE['daily'])
def linked(db,s,other,t):
    def prices(k):
        rows=db.execute('SELECT t,data FROM bars WHERE s=? AND t>=? AND t<? AND (t+60000)%900000=0 ORDER BY t',(k,t-97*15*MIN,t))
        return np.array([json.loads(d)['close'] for _,d in rows])
    x,y=prices(s),prices(other)
    if min(len(x),len(y))<97:return True
    x,y=np.diff(np.log(x)),np.diff(np.log(y))
    return min(np.std(x),np.std(y))<1e-12 or abs(np.corrcoef(x,y)[0,1])>=.7
def plan(db,a,s,p,q,rules,liquid,t,decision):
    c=CFG['policies'][a['policy']]
    eq=a['equity'];tick=rules['tick'];step=rules['step']
    cost=.0012*p['reference_price']/(p['atr']*c['sl'])
    observed=a['mode']=='observed'
    price=ceil(q['ask'] if observed else q['open'],tick)
    stop=floor(p['reference_price']-p['atr']*c['sl'],tick)
    dist=price-stop
    tp=ceil(price+dist*c['tp'],tick)
    items=a['positions']
    room=min(eq*RULE['symbol'],eq*RULE['exposure']-sum(x['qty']*x['mark'] for x in items.values()))
    correlated=sum(x['qty']*x['mark'] for k,x in items.items() if linked(db,s,k,decision))
    risk_room=eq*RULE['total_risk']-sum(x['risk'] for x in items.values())
    capital=eq*(.5 if a['drawdown']>=RULE['drawdown'] else 1)
    reason=''
    if a['halt'] or eq<=0:reason='daily halt'
    elif any(u.get('unresolved') for u in items.values()):reason='unresolved position'
    elif s in items:reason='already held'
    elif len(items)>=RULE['slots']:reason='slots'
    elif t<a['cooldown'].get(s,0):reason='cooldown'
    elif c['cap'] and cost>c['cap']:reason='cost cap'
    elif dist<=0 or stop<=0 or not (rules['min_price']<=stop<price<tp<=rules['max_price']):reason='invalid levels'
    elif risk_room<=0:reason='risk limit'
    if reason:return {},reason
    spread=q['spread']/2/price if observed else .0001
    friction=.0005+spread
    qty,want,loss=size(capital,eq,a['cash'],price,dist,1.,friction,RULE['buffer'],step,RULE['risk'],risk_room,
        min(room,eq*RULE['cluster']-correlated,rules['max_value']),liquid*RULE['participation'])
    qty=floor(min(qty,rules['max_qty'],q['ask_qty'] if observed else qty),step)
    if qty<rules['min_qty'] or qty*price<rules['min_value'] or qty<=0:return {},'size or liquidity'
    val=qty*price
    return dict(entry_price_estimate=price,stop_loss=stop,take_profit=tp,stop_distance_percent=100*dist/price,
        target_distance_percent=100*(tp-price)/price,position_quantity=qty,position_notional=val,estimated_cost_r=cost,
        estimated_commission=.0008*val,estimated_slippage=.0002*val,estimated_spread=spread*2*val,
        risk_budget_usdt=min(capital*RULE['risk'],risk_room),planned_risk_usdt=qty*loss,partial=qty+step<want),''
def recommendation(a,s,t,state,model,pred=None):
    key=f"{a['id']}:{s}:{t}"
    policy=CFG['policies'][a['policy']]
    fields='reference_price entry_price_estimate stop_loss take_profit stop_distance_percent target_distance_percent atr risk_budget_usdt planned_risk_usdt position_quantity position_notional estimated_commission estimated_spread estimated_slippage estimated_cost_r baseline_expected_net_r baseline_p_tp baseline_p_sl baseline_p_timeout'.split()
    r=dict.fromkeys(fields)
    r.update(account=a['id'],signal_id=key,symbol=s,venue='Binance',market='Spot',direction='LONG',decision=state,decision_timestamp=t,
        model_name=model['model'],model_version=model['version'],entry_policy=a['entry'],exit_policy=a['policy'],entry_valid_until=t+MIN+5000,
        risk_reward_ratio=policy['tp'],maximum_holding_minutes=policy['hold'],feature_quality=state,model_freshness='SHADOW_ONLY',
        probability_target_definition=model['barrier'],rejection_reason=state,paper_only=True)
    if pred:
        r.update(reference_price=pred['reference'],atr=pred['risk']*pred['reference']/1.5,baseline_expected_net_r=pred['expected_net_r'],
            **dict(zip(('baseline_p_tp','baseline_p_sl','baseline_p_timeout'),pred['calibrated'])))
    return r
def charge(a,value,halfspread):
    # Observed quotes already include the spread. Keep an attribution, never debit it twice.
    a['commission']+=value*.0004;a['slippage']+=value*.0001
    a['spread']+=halfspread
    return value*(.0005 if a['mode']=='observed' else .0006)
def reject(db,a,s,t,reason):
    a['rejected']+=1
    event(db,'rejections',str(a['id'])+s,t,dict(account=a['id'],symbol=s,time=t,reason=reason))
def fill(db,a,s,p,q,rules,liquid,t):
    at=p['decision_timestamp']
    if t<at+MIN or q['time']<at+MIN:return False
    if t>p['entry_valid_until'] or t-q['time']>3000:
        reject(db,a,s,t,'expired');return True
    x,why=plan(db,a,s,p,q,rules,liquid,t,at)
    if why:reject(db,a,s,t,why);return True
    value=x['position_notional']
    fee=charge(a,value,x['estimated_spread']/2)
    a['cash']-=value+fee
    a['positions'][s]=dict(symbol=s,account=a['id'],price=x['entry_price_estimate'],qty=x['position_quantity'],entry_fee=fee,
        mark=x['entry_price_estimate'],stop=x['stop_loss'],target=x['take_profit'],risk=x['planned_risk_usdt'],opened=t,
        deadline=at+(1+p['maximum_holding_minutes'])*MIN,signal=at,last=t,delay=t-at,mode=a['mode'],partial=x['partial'],
        entry_spread=x['estimated_spread']/2,unresolved=False)
    event(db,'entries',str(a['id'])+s,t,a['positions'][s])
    mark(a,t)
    return True
def close(db,a,s,t,price,why,available,spread,rule,recovery=False):
    pos=a['positions'][s]
    n=min(pos['qty'],floor(available,rule['step']))
    if n<=0:return
    price=floor(price,rule['tick'])
    val=n*price
    if n<rule['min_qty'] or val<rule['min_value']:
        pos.update(unresolved=True,issue='below minimum exit');return
    part=n/pos['qty'];entry=pos['entry_fee']*part
    half=n*spread/2 if a['mode']=='observed' else .0001*val
    fee=charge(a,val,half)
    net=n*(price-pos['price'])-fee-entry
    a['cash']+=val-fee;a['realized']+=net
    trade=dict(account=a['id'],symbol=s,entry_time=pos['opened'],exit_time=t,entry=pos['price'],exit=price,
        reason=why,qty=n,net=net,realized_r=net/(pos['risk']*part),fees=entry+fee,spread=half+pos['entry_spread']*part,
        mode=a['mode'],delay_ms=pos['delay'],recovered=recovery,partial=part<1-1e-8)
    if not event(db,'trades',str(a['id'])+s,t,trade):raise ValueError('duplicate fill')
    if part>=1-1e-8:
        del a['positions'][s]
        a['closed']+=1;a['cooldown'][s]=(t//MIN+1+RULE['cooldown'])*MIN
    else:
        for k in ['qty','risk','entry_fee','entry_spread']:pos[k]*=1-part
        pos['closing']=why
    mark(a,t)
def minute_exit(p,row):
    o,h,l,c=[row[k] for k in ('open','high','low','close')]
    if o<=p['stop']:return o,'SL'
    if o>=p['target']:return p['target'],'TP'
    if l<=p['stop']:return p['stop'],'SL'
    if h>=p['target']:return p['target'],'TP'
    if row['close_time']+1>=p['deadline']:return c,'TIMEOUT'
    return None
def quote_exit(db,a,s,t,q,rule):
    p=a['positions'][s]
    if p['unresolved'] or t<=p['last']:return
    p.update(last=t,mark=q['bid'])
    reason=p.get('closing') or ('SL' if q['bid']<=p['stop'] else 'TP' if q['bid']>=p['target'] else 'TIMEOUT' if t>=p['deadline'] else None)
    if reason:close(db,a,s,t,q['bid'],reason,q['bid_qty'],q['spread'],rule)
    mark(a,t)

