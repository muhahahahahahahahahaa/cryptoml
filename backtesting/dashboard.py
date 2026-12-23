"""Offline local dashboard with embedded, bounded replay windows."""
import json
import numpy as np
from .config import REPORT,atomic

def dashboard(ui,summary,audit):
    obj=json.dumps([ui,summary,audit],allow_nan=False,separators=(',',':'),
                   default=lambda x:x.item() if isinstance(x,np.generic) else str(x))
    atomic(REPORT/'backtesting_dashboard.html',
           lambda p:p.write_text(HTML.replace('__DATA__',obj),encoding='utf8'))

HTML="""<!doctype html><html><head><meta charset=utf-8><title>CryptoML · Portfolio lab</title>
<meta name=viewport content="width=device-width,initial-scale=1">
<style>
*{box-sizing:border-box}body{margin:0;background:#091320;color:#e2ebf5;font:14px system-ui}
header,main,nav{max-width:1460px;margin:auto;padding:20px 4%}h1{font-size:30px;letter-spacing:-1px;margin:10px 0}
b{color:#4bddbc}small,label{color:#98b1ca}aside{color:#f5c36c}nav{display:flex;gap:20px;flex-wrap:wrap;position:sticky;top:0;background:#091320;z-index:1}
select{display:block;background:#12243a;border:1px solid #2d4760;border-radius:7px;color:white;padding:10px;margin-top:4px}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
article{border:1px solid #21344b;border-radius:14px;background:#101e30;padding:19px;overflow:auto}
h3{margin:0 0 14px}svg{display:block;width:100%;max-height:320px}.wide{grid-column:1/-1}
table{width:100%;font-size:13px;text-align:right;border-collapse:collapse}td,th{padding:6px;border-bottom:1px solid #23384e}td:first-child{text-align:left}
tr:hover{background:#1d3751}.metrics{display:flex;gap:20px;flex-wrap:wrap;justify-content:space-between}.metrics strong{font-size:22px;display:block}
.row{display:grid;grid-template-columns:150px auto 92px;align-items:center;margin:8px 0;font-size:12px}i{height:8px;border-radius:3px}.scroll{max-height:340px;overflow:auto}
@media(max-width:800px){main{display:block}article{margin-bottom:12px}nav{position:static}}
</style></head><body><header><b>CRYPTOML &nbsp; / &nbsp; DEVELOPMENT OOF</b><h1>Portfolio research</h1>
<aside>Exploratory simulations only · Holdout locked · Approximate margin and fills · No live orders</aside>
<p><small>A / B Spot CatBoost · C Spot XGBoost · D Technical Long · E Mean reversion · F Enriched Long · G Technical Short · H Enriched Short · Combined A+D+H</small></p></header>
<nav><label>Portfolio<select id=plan></select></label><label>Calibration<select id=method></select></label>
<label>Risk & execution<select id=test></select></label><label>Replay symbol<select id=symbol></select></label><label>Trade sample<select id=trade></select></label></nav>
<main></main><script>
const [book,summary,audit]=__DATA__
const $=k=>document.getElementById(k),root=document.querySelector('main'),fmt=(x,d=2)=>x==null?'—':Number(x).toFixed(d),pct=x=>x==null?'—':fmt(x*100)+'%'
function menu(k,items){let el=$(k),val=el.value;el.replaceChildren(...[...new Set(items)].map(v=>new Option(v,v)));if(items.includes(val))el.value=val;return el.value}
function card(title,content,wide=false){root.insertAdjacentHTML('beforeend','<article class="'+(wide?'wide':'')+'"><h3>'+title+'</h3>'+content+'</article>')}
function table(labels,rows){return '<div class=scroll><table><tr>'+labels.map(k=>'<th>'+k+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</table></div>'}
function line(a,col,format){let hi=Math.max(...a),lo=Math.min(...a),pts=a.map((x,i)=>[i*780/(a.length-1),178-165*(x-lo)/(hi-lo||1)].join(',')).join(' ')
return '<small>'+format(lo)+' → '+format(hi)+'</small><svg viewBox="0 0 780 190"><polyline fill="none" stroke-width="2.4" stroke="'+col+'" points="'+pts+'"/></svg>'}
function bars(obj){let m=Math.max(.00001,...Object.values(obj).map(Math.abs));return Object.entries(obj).map(([k,v])=>'<div class=row><span>'+k+'</span><i style="width:'+100*Math.abs(v)/m+'%;background:'+(v<0?'#fc887e':'#4bddbc')+'"></i><span>'+fmt(v)+'</span></div>').join('')||'No activity'}
function candle(t){
 let a=t.candles,hi=Math.max(...a.map(x=>x[1]),t.target>1e20?0:t.target),lo=Math.min(...a.map(x=>x[2]),t.stop||t.entry_price),y=v=>240-210*(v-lo)/(hi-lo||1),w=700/a.length
 let s='<svg viewBox="0 0 860 270">'
 a.forEach(([o,h,l,c],i)=>{let x=w*(i+.5),color=o<=c?'#52d6af':'#f38b7e';s+='<path stroke="'+color+'" d="M'+x+' '+y(h)+'V'+y(l)+'"/><rect fill="'+color+'" x="'+(x-w*.3)+'" y="'+Math.min(y(o),y(c))+'" width="'+w*.6+'" height="'+Math.max(.7,Math.abs(y(c)-y(o)))+'"/>'})
 let k=0
 for(let [tag,v] of Object.entries({Entry:t.entry_price,SL:t.stop,TP:t.target,Exit:t.exit_price})){
 if(v<=0||v>1e20)continue
 let col=['#b6caf2','#fc887e','#4bddbc','#fed384'][k++]
 s+='<path stroke="'+col+'" stroke-dasharray="4 4" d="M0 '+y(v)+'H700"/><text fill="'+col+'" x="710" y="'+(k*42)+'">'+tag+' '+Number(v).toPrecision(6)+'</text>'}
 return s+'</svg><small>'+t.symbol+' · '+t.exit_type+' · '+fmt(t.net)+' USDT · 1m data grouped into '+a.length+' bars</small>'
}
function render(){
 root.innerHTML=''
 let rows=summary
 for(let k of ['plan','method','test']){let v=menu(k,rows.map(r=>r[k]));rows=rows.filter(r=>r[k]==v)}
 let r=rows[0],a=book[r.scenario],s=menu('symbol',['ALL',...a.trades.map(x=>x.symbol)]),tr=a.trades.filter(t=>s=='ALL'||t.symbol==s)
 let label=t=>new Date(t.entry_ms).toISOString().slice(0,16)+' '+t.symbol,trade=menu('trade',tr.map(label)),picked=tr.find(t=>label(t)==trade)
 card(r.scenario+' · '+a.dates[0]+' — '+a.dates.at(-1),'<div class=metrics>'+Object.entries({'Final USDT':fmt(r.final),'Return':pct(r.total_return),'Drawdown':pct(r.max_drawdown),'Sharpe':fmt(r.sharpe),'Trades':r.trades,'Unresolved':r.unresolved,'Liquidations':r.liquidations}).map(([k,v])=>'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')+'</div>',true)
 card('Daily equity · USDT',line(a.equity,'#4bddbc',x=>fmt(x)),true)
 card('Drawdown · daily close',line(a.dd.map(x=>-x),'#fc887e',pct))
 card('Time in market',line(a.exposure,'#82acff',pct))
 card('Monthly returns', '<div style="display:grid;grid-template-columns:repeat(6,1fr);gap:4px">'+a.monthly.map(x=>'<div style="padding:6px;background:rgba('+(x.return>=0?'32,200,160':'242,89,99')+','+Math.min(.85,.12+Math.abs(x.return)*4)+')">'+x.period+'<br>'+pct(x.return)+'</div>').join('')+'</div>')
 card('Annual returns',table(['Year','Return'],a.yearly.map(x=>[x.period,pct(x.return)]))+'<p>Best '+pct(r.best_month)+' · Worst '+pct(r.worst_month)+'</p>')
 let compare=rs=>table(['Scenario','Return','DD','Trades','Sharpe'],rs.map(x=>[x.scenario,pct(x.total_return),pct(x.max_drawdown),x.trades,fmt(x.sharpe)]))
 card('Strategies & benchmarks · different start dates',compare(summary.filter(x=>x.test=='base')))
 card('Risk & stress comparison',compare(summary.filter(x=>x.test!='base')))
 card('Trade replay',picked?candle(picked):'No selected trade')
 card('Trade history · sample of up to 24',table(['UTC','Side','USDT','Exit'],tr.map(t=>[label(t),t.side>0?'Long':'Short',fmt(t.net),t.exit_type])))
 card('Symbol PnL · USDT',bars(a.symbol));card('Direction PnL · USDT',bars({Long:a.side['1']||0,Short:a.side['-1']||0}))
 card('Cost breakdown · USDT',bars({Commission:r.commission,Spread:r.spread,Slippage:r.slippage,Funding:r.funding}))
 card('Rejected signals',bars(a.reasons))
 card('Monte Carlo · 7-day final equity frequencies',a.mc.length?'<div style="height:120px;display:flex;align-items:end;gap:2px">'+a.hist.map(n=>'<i style="background:#70aaff;width:3%;height:'+n*100/Math.max(...a.hist)+'%"></i>').join('')+'</div>'+table(['Days','P2.5','P50','P97.5','P(loss)'],a.mc.map(x=>[x.block,fmt(x['final2.5']),fmt(x.final50),fmt(x['final97.5']),pct(x.negative)])):'Base scenarios only')
 card('Retrospective exclusions · retained USDT',bars(Object.fromEntries(a.remove.map(x=>[x.diagnostic,x.remaining_pnl]))))
 card('EV audit · Spearman correlation',table(['Method','Return / net','R / R','Return / R','R / net'],audit.map(x=>[x.method,...[x.expected_vs_net,x.expected_r_vs_realized_r,x.expected_vs_realized_r,x.expected_r_vs_net].map(v=>fmt(v,4))])),true)
 document.body.dataset.ready='yes'
}
document.querySelectorAll('select').forEach(el=>el.onchange=render)
render()
if(location.hash=='#test'){for(const el of document.querySelectorAll('select')){el.selectedIndex=el.options.length-1;render()}document.body.dataset.test=document.querySelectorAll('article').length}
</script></body></html>"""

