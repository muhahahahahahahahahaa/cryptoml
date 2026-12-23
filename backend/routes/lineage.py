"""Static data lineage. Lower bounds refer to first computable output, never convergence."""
from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[2]
COLUMNS=list(json.loads((ROOT/'ml/schema.json').read_text()))[:266]
TF={'15m':15,'30m':30,'1h':60,'4h':240}
BARS=503
TECH=[1]*10+[20,20,15,26,34,34,20,20,20,14,20,1,28,14,16,50,100,200,10,10,9,26,52,78,15,20,20,1,2,6,1,1,1,21,1,1,200,14,21]
PATTERN=[1]*4+[6]*4+[7]*4+[8]*4+[7]*4+[1]*3+[8]*2
VOLUME=[1,6,21,20,1,21,11,11,1,1,51,21,51,21,21,3,2,101,21,1,11,11,21,21,1,10,1,21]
def dependency(name):
    tf,k=name[2:].split('_',1) if name.startswith('tf') else ('15m',name)
    i=COLUMNS.index(k)
    lag=0;state='finite';null='NaN during warmup or undefined denominator'
    fn='data_quality.kernel'
    parents='close'
    if i<10:
        n=1;parents='closed OHLCV trades and taker flow from 1m';fn='paperlab.features.aggregate';null='discard incomplete bar'
    elif i<49:
        n=TECH[i]
        parents={19:'high low close',20:'quote_asset_volume volume',21:'close volume',22:'high low close',23:'high low close',24:'stoch_k',28:'high low close',29:'supertrend',30:'high low',31:'high low',32:'ichimoku_tenkan ichimoku_kijun',33:'high low',34:'high low close volume',35:'high low close volume',36:'high low close',37:'volume taker_buy_volume',40:'open close',41:'open close high',42:'open close low',43:'volume',44:'volume taker_buy_volume',45:'volume taker_buy_volume',46:'close ema_200',47:'atr_14 close',14:'macd',15:'macd macd_signal'}.get(i,'close')
        if i in (11,13,14,15,25,26,27,46):state='EMA first price seed; signal starts at 26; asymptotic'
        if i in (12,19,22,47):state='Wilder mean seed then recursive; asymptotic'
        if i in (28,29):state='ATR10 + carried bands and direction; event dependent'
        if i==21:state='cumulative since reset'
    elif i<74:
        fn='candlestick.PatternStream.update';n=PATTERN[i-49];parents='open high low close'
    elif i<94:
        fn='market_structure.StructureStream.update';lag=3
        n=7 if i in (74,75,88,89,90,91) else 14
        parents='high low' if i<76 else 'swing_high swing_low high low close'
        if i>=76:state='last pivots; ATR14 comparisons; votes and break history persist'
        null='event dependent after minimum; trend requires comparable pivots on both sides'
    elif i<124:
        fn='support_resistance.SRStream.update';lag=3
        n=14 if 114<=i<122 else 19
        parents='swing_high swing_low last_swing_high last_swing_low high low close volume'
        state='ATR14 + volume; 64 zones; two contacts 5 apart; last activity expiry >500; retest 20; failure 5'
        null='event flags zero from 14; ranked levels require qualifying zones'
    elif i<196:
        fn='multi_timeframe.combine';tf='all'
        parents=('rsi_14' if 'rsi' in k else 'adx_14' if 'adx' in k else 'volume_ratio' if 'volume' in k else
                 'close atr_14 '+k.split('_')[1]+'_1 '+k.split('_')[1]+'_zone_width' if 'confluence' in k else 'market_trend')
        n={'rsi_14':15,'adx_14':28,'volume_ratio':21,'market_trend':14}.get(parents,19)
        state='inherits aligned parent state; weights .20/.25/.35/.20';lag=3 if n in (14,19) else 0
        null='finite contributors only; alignment/conflict, confluence and volume require >=2'
        if k.endswith(('_count','_count_total')):n=1
    elif i<226:
        fn='chart_patterns.ChartStream.update';n=21;lag=3
        parents='high low close volume swing_high swing_low last_swing_high last_swing_low'
        state='ATR14; 10..200 bars; 64 pivots; pending confirmations and age'
        null='flags/counts from 21; metadata requires confirmed pattern'
    elif i<238:
        fn='advanced_volume.profiles';n=96;parents='1440 closed 1m high low volume + 15m close'
        null='requires full minute profile; missing node may remain NaN'
    else:
        fn='advanced_volume.dynamics';n=VOLUME[i-238]
        parents='volume taker_buy_volume' if i<248 else 'volume'
        if i in (244,245,258,259):
            parents+=' swing_high swing_low last_swing_high last_swing_low'
            state='previous confirmed pivot comparison; needs two same-side pivots';lag=3
        if i in (238,239,240,241,246,247,262,263,264):state='cumulative / recursive since reset'
        if i in (254,260,261,265):parents+=' high low open close'
        if i in (256,257):parents+=' number_of_trades'
        if i in (260,261,265):parents+=' taker_buy_volume'
        if i==265:parents+=' bullish_bos bearish_bos';state='inherits break state';lag=3
        if i in (262,263):parents+=' high low close'
        if i==264:parents+=' close'
    if name.startswith('tf'):fn+=' -> multi_timeframe.MTFStream.update'
    return dict(feature=name,source=tf,calculation=fn,parents=parents,min_bars=n,initialization=state,confirmation_bars=lag,missing=null,
        gap='reset all streams on unfilled minute boundary; no forward fill',exact_503=False,
        risk_direct=k in ('close','atr_14') and tf=='15m',execution_direct=name in ('close','atr_14'),entry_direct=name in ('close','atr_14'))
def graph(models):
    result=[]
    for col in COLUMNS:
        d=dependency(col)
        for k in ('M0','M3'):d[k]=col in models.get(k,{}).get('columns',[])
        d['entry_via']='|'.join(e for k,e in [('M0','E1'),('M3','E3')] if d[k])
        result.append(d)
    return result

