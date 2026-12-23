"""Standalone SVG dashboard. No requests or external scripts."""
from .common import *
from .extract import FOCUS

def build(scope):
    root,r=path(scope)
    read=lambda k:pd.read_csv(r/(k+'.csv'))
    d=pd.read_parquet(root/'daily.parquet')
    d['month']=pd.to_datetime(d.time,unit='ms').dt.strftime('%Y-%m')
    times=[]
    for key,x in d.groupby('name'):
        eq=x.equity
        a=x.ret.rolling(90,min_periods=30)
        z=x.assign(sharpe=np.sqrt(365)*a.mean()/a.std(),dd=eq/eq.rolling(90,min_periods=1).max()-1)
        times.append(z.groupby('month').tail(1))
    features=read('feature_drift')
    dec=read('signal_decay')
    data=dict(funnel=dec,monthly=read('monthly_signal_coverage'),regime=read('regime_timeline'),
        distribution=read('ev_distribution').query("symbol=='ALL'"),board=read('strategy_validation_leaderboard'),
        drift=features[features.feature.isin(FOCUS)],recent=read('recent_performance'),
        select=read('selection_stability'),sensitivity=read('strategy_b_stress_test'),
        freq=read('day_trading_suitability'),overfit=read('overfitting_metrics'),rolling=pd.concat(times))
    payload={k:json.loads(v.to_json(orient='records',double_precision=8)) for k,v in data.items()}
    html=HTML.replace('PAYLOAD',json.dumps(payload,separators=(',',':')))
    if scope=='full':
        from .findings import findings
        findings()
    atomic(r/'strategy_validation_dashboard.html',lambda p:p.write_text(html,encoding='utf-8'))


HTML="""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CryptoML | Signal decay</title><style>
*{box-sizing:border-box}body{margin:0;background:#091220;color:#edf4ff;font:14px system-ui}header,nav,main{max-width:1520px;padding:18px 4%;margin:auto}
header{padding-top:38px}header b{letter-spacing:2px}h1{font-size:36px;margin:8px 0;letter-spacing:-1.1px}b{color:#49dec0}small,label{color:#a9bfdb}aside{color:#ffd28c}nav,.tiles{display:flex;flex-wrap:wrap;gap:20px}
nav{position:sticky;top:0;background:#091220;z-index:1}select{color:white;background:#192a42;border:1px solid #304966;border-radius:7px;padding:10px;display:block;margin-top:6px;min-width:145px}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px}article{padding:18px;background:#101e31;border:1px solid #213853;border-radius:15px;overflow:auto}
h3{margin:0 0 12px}.wide{grid-column:1/-1}.tiles{justify-content:space-between}strong{display:block;font-size:22px}svg{display:block;width:100%}
.row{display:grid;grid-template-columns:130px auto 105px;gap:8px;margin:6px;font-size:12px}i{height:9px;border-radius:3px}
table{width:100%;border-collapse:collapse;text-align:right;font-size:12px}td,th{padding:7px;border-bottom:1px solid #2d3f56}td:first-child{text-align:left}
.box{max-height:325px;overflow:auto}tr:hover{background:#213955}@media(max-width:780px){main{display:block}article{margin-bottom:15px}nav{position:static}}</style></head>
<body><header><b>CRYPTOML &nbsp;·&nbsp; DEVELOPMENT RESEARCH</b><h1>Signal decay & policy validation</h1>
<aside>Exploratory OOF · No independent holdout results · No live trading</aside>
<p><small>A · CatBoost top 1% &nbsp; B · CatBoost &gt;0.10R &nbsp; C · XGBoost &gt;0.20R &nbsp; D · Futures LightGBM &gt;0.05R</small></p></header>
<nav><label>Signal funnel<select id=plan></select></label><label>Symbol · funnel only<select id=sym></select></label><label>Period<select id=year></select></label>
<label>Portfolio curves<select id=policy></select></label><label>Recent comparison<select id=period></select></label></nav>
<main></main><script>
const d=PAYLOAD, $=id=>document.getElementById(id),root=document.querySelector('main'),fmt=(x,n=3)=>x==null?'—':Number(x).toFixed(n),pct=x=>x==null?'—':fmt(100*x,2)+'%',sum=(a,k)=>a.reduce((s,r)=>s+(r[k]||0),0)
function menu(id,v,def){let el=$(id),val=el.value||def;el.replaceChildren(...[...new Set(v)].map(x=>new Option(x,x)));if(v.map(String).includes(val))el.value=val;return el.value}
function card(t,h,wide=false){root.insertAdjacentHTML('beforeend','<article class="'+(wide?'wide':'')+'"><h3>'+t+'</h3>'+h+'</article>')}
function table(h,rows){return '<div class=box><table><tr>'+h.map(k=>'<th>'+k+'</th>').join('')+'</tr>'+rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table></div>'}
function bars(rows){let m=Math.max(.0000001,...rows.map(x=>Math.abs(x[1])));return rows.map(([k,x])=>'<div class=row><span>'+k+'</span><i style="width:'+100*Math.abs(x)/m+'%;background:'+(x<0?'#ff897a':'#52dfb9')+'"></i><span>'+Number(x).toLocaleString()+'</span></div>').join('')}
function line(a,keys,format=fmt){if(!a.length)return 'No observations';let v=a.flatMap(r=>keys.map(k=>r[k])).filter(x=>x!=null),lo=Math.min(...v),hi=Math.max(...v)
if(!v.length)return 'Insufficient observations'
let c=['#53d9b8','#ffaf67','#7faaff'],s=keys.map((k,i)=>'<span style="color:'+c[i]+'">'+k+'</span>').join(' · ')
s+='<svg viewBox="0 0 620 185"><path stroke="#304862" d="M8 15H612 M8 90H612 M8 165H612"/>'
for(let [i,k] of keys.entries()){let pts=a.map((r,j)=>r[k]==null?null:[8+604*j/Math.max(a.length-1,1),165-(r[k]-lo)*150/(hi-lo||1),r]).filter(Boolean)
s+='<polyline stroke="'+c[i]+'" fill="none" stroke-width="2" points="'+pts.map(x=>x.slice(0,2).join(',')).join(' ')+'"/>'
s+=pts.map(([x,y,r])=>'<circle cx="'+x+'" cy="'+y+'" r="2.8" fill="'+c[i]+'"><title>'+r.month+' · '+format(r[k])+'</title></circle>').join('')}
return s+'</svg><small>'+a[0].month+' → '+a.at(-1).month+' &nbsp; · &nbsp; range '+format(lo)+' … '+format(hi)+'</small>'}
function render(){
 root.innerHTML=''
 let plan=menu('plan',['A','B','C','D'],'B'),g=d.monthly.filter(x=>x.plan==plan),sym=menu('sym',g.map(x=>x.symbol),'ALL'),yr=menu('year',['All',...g.map(x=>String(x.year))],'All'),pol=menu('policy',d.board.map(x=>x.name),'B'),per=menu('period',d.recent.map(x=>x.period),'last12')
 let filter=x=>yr=='All'||x.month.startsWith(yr),f=g.filter(x=>x.symbol==sym&&filter(x)),m=d.funnel.filter(x=>x.plan==plan&&filter(x)),p=d.rolling.filter(x=>x.name==pol&&filter(x))
 let keys=['opportunities','predictions','valid_atr','eligible','passed','rejected','executed']
 card('Signal funnel · '+plan+' / '+sym,'<div class=tiles>'+keys.map(k=>'<small>'+k+'<strong>'+sum(f,k).toLocaleString()+'</strong></small>').join('')+'</div>',true)
 card('Monthly frequency',line(f,['passed','executed'],x=>fmt(x,0)))
 card('Signal inactivity · days',line(f,['days_since_signal','longest_idle_days'],x=>fmt(x,1)))
 card('EV distribution · all symbols',line(d.distribution.filter(x=>x.plan==plan&&filter(x)),['q95','q99','q100']))
 card('Threshold & coverage',line(f,['threshold','coverage','ev_max']))
 card('Model predictions · TP',line(f,['raw_p_tp','logistic_p_tp'],pct))
 card('Regime timeline · opportunity share',line(d.regime.filter(x=>x.plan==plan&&filter(x)),['bull','bear','high_vol'],pct))
 let model=plan=='D'?'lightgbm':plan=='C'?'xgboost':'catboost',dr=d.drift.filter(x=>x.model==model),folds=[...new Set(dr.map(x=>x.fold))]
 card('Feature drift · PSI by fold · '+model,table(['Feature',...folds],[...new Set(dr.map(x=>x.feature))].map(k=>[k,...folds.map(t=>{let x=dr.find(v=>v.feature==k&&v.fold==t)?.psi;return '<span style="padding:5px;background:rgba(255,140,78,'+Math.min(.9,(x||0)*2)+')">'+fmt(x,2)+'</span>'})])),true)
 let trail=d.funnel.filter(x=>x.plan==plan).map((x,i,a)=>{let z=a.slice(Math.max(0,i-2),i+1);return {...x,expectancy:sum(z,'realized_net')/(sum(z,'executed')||1)}}).filter(filter)
 card('Rolling expectancy · 3 months · USDT',line(trail,['expectancy']))
 card('90-day Sharpe · '+pol,line(p,['sharpe']))
 card('90-day drawdown · '+pol,line(p,['dd'],pct))
 card('Equity · '+pol,line(p,['equity'],x=>fmt(x,2)))
 card('Policy comparison · full period',table(['Policy','Trades','Return','DD','Sharpe'],d.board.map(x=>[x.name,x.trades,pct(x.total_return),pct(x.max_dd),fmt(x.sharpe,2)])))
 card('Recent performance · '+per,table(['Policy','Trades','Return','DD'],d.recent.filter(x=>x.period==per).map(x=>[x.name,x.trades,pct(x.total_return),pct(x.max_dd)])))
 card('Walk-forward decisions',table(['Window','Start','Frozen policy','Return'],d.select.map(x=>[x.mode,new Date(x.start).toISOString().slice(0,7),x.chosen,pct(x.total_return)])))
 card('Parameter stability · fixed EV',table(['Threshold','Trades','Return','DD'],d.board.filter(x=>x.name.startsWith('fixed')||x.name=='B').map(x=>[x.name=='B'?'0.10R':x.name,x.trades,pct(x.total_return),pct(x.max_dd)])))
 card('B risk & execution · final USDT',bars(d.sensitivity.map(x=>[x.name,Math.round(x.final)])))
 card('Block uncertainty · '+pol,table(['Days','Daily low','Daily high','Adjusted p'],d.overfit.filter(x=>x.name==pol).map(x=>[x.block,pct(x.mean_low),pct(x.mean_high),fmt(x.adjusted)])))
 document.body.dataset.ready='yes'
}
document.querySelectorAll('select').forEach(x=>x.onchange=render);render()
if(location.hash=='#test'){for(let x of document.querySelectorAll('select')){x.selectedIndex=x.options.length-1;render()}document.body.dataset.test=document.querySelectorAll('article').length}
</script></body></html>"""

if __name__=='__main__':launch(build)
