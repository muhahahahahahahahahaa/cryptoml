from .config import *

def build():
    r=REPORT/'full';root=ROOT/'full'
    def read(n):return pd.read_csv(r/(n+'.csv'))
    def pack(f):return json.loads(f.to_json(orient='records',double_precision=9))
    data={k:pack(read(n)) for k,n in dict(board='combined_policy_leaderboard',cost='cost_latency_stress',
        rec='recommendation_examples',recent='recent_performance',fx='factor_interactions',main='factor_effects',
        stats='statistical_validation',timeline='selection_stability').items()}
    data.update(curves={},replay={})
    for (e,name),g in pd.read_parquet(root/'daily.parquet').groupby(['entry','policy']):
        key=e+'_'+name
        data['curves'][key]=g.equity.round(5).tolist()
        if name=='walk':continue
        l=pd.read_parquet(root/'evaluations'/e/(name+'.parquet'))
        data['replay'][key]=[]
        for x in l.drop_duplicates('symbol').itertuples():
            s=int(x.entry);end=int(x.exit)
            bars=tape()[int(x.asset)][s:end+1,:4]
            if x.unresolved or not np.isfinite(bars).all():continue
            data['replay'][key].append(dict(symbol=x.symbol,utc=int(x.entered),price=x.entry_price,stop=[x.stop]*len(bars),
                tp=[x.target],fills=[[end-s,x.exit_price,x.qty]],bars=bars.tolist(),net=x.net,r=x.R))
    html=HTML.replace('__DATA__',json.dumps(data,separators=(',',':'),allow_nan=False))
    atomic(r/'combined_dashboard.html',lambda q:q.write_text(html,encoding='utf8'))
HTML="""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CryptoML · Exit research</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0a111b;color:#eef3fb;font:14px system-ui;font-variant-numeric:tabular-nums}
header,nav,main{max-width:1520px;margin:auto;padding:18px 3vw}header{padding-bottom:0}small,th,label,p{color:#95afc7}h1{font-size:30px;margin:6px 0}nav{background:#0a111bf5;position:sticky;top:0;z-index:3;display:flex;gap:14px;flex-wrap:wrap}
select,input,button{color:white;background:#142336;border:1px solid #37506b;padding:8px;border-radius:6px;margin:4px}main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}
article{padding:16px;background:#101e2e;border:1px solid #223649;border-radius:12px;overflow:auto;max-height:470px}.wide{grid-column:1/-1}h2{font-size:16px;margin:0 0 14px}
table{width:100%;border-collapse:collapse;font-size:13px;text-align:right}td,th{border-bottom:1px solid #24374c;padding:8px}th{position:sticky;top:-16px;background:#101e2e}
.pos,b{color:#5ee3c0}.neg{color:#ff879e}canvas{width:100%;height:265px}svg{width:100%;height:125px}#summary{display:flex;flex-wrap:wrap;gap:35px}strong{display:block;font-size:24px}#slider{width:55%;vertical-align:middle}
@media(max-width:850px){main{grid-template-columns:100%}nav{position:static}}
</style><header><small>CRYPTOML &nbsp; / &nbsp; EXIT RESEARCH V2 &nbsp; / &nbsp; 64 portfolios</small><h1>Combined exits · 2 × 2 × 2 × 2</h1>
<p>Spot Long · Development through 30 Nov 2025 UTC · Simulation only · No alternative win probabilities</p></header>
<nav><label>Entry<select id=e></select></label><label>Exit<select id=p></select></label><label>Replay symbol<select id=s></select></label>
<label>Portfolio from<input type=date id=a min=2022-06-01 max=2025-11-30 value=2022-06-01></label><label>Through<input type=date id=b min=2022-06-01 max=2025-11-30 value=2025-11-30></label></nav>
<main><article class=wide id=summary></article><article><h2>Portfolio equity · USDT</h2><div id=equity></div></article><article><h2>Daily drawdown · selected range</h2><div id=draw></div></article>
<article class=wide><h2>Trade replay · first resolved trade per symbol where available</h2>
<small>1m candles · blue entry · red stop · green targets · amber fills · drag to inspect</small>
<canvas width=1400 height=300></canvas><button id=play>Play</button><input id=slider type=range min=1><span id=clock></span><div id=info></div></article>
<article id=months></article><article id=policy></article><article id=eff></article><article id=cost></article><article class=wide id=compare></article><article class=wide id=rec></article><article id=sl></article><article id=hold></article><article id=fx></article><article id=ci></article><article id=recent></article><article id=walk></article></main>
<script>
const d=__DATA__,q=id=>document.getElementById(id),opt=a=>a.map(x=>'<option>'+x+'</option>').join(''),pct=x=>(x*100).toFixed(2)+'%',fmt=x=>x==null?'—':typeof x=='number'?Number(x.toPrecision(6)):x,day=86400000,first=Date.UTC(2022,5,1),date=t=>new Date(t).toISOString().slice(0,16)
q('e').innerHTML=opt(['E1 M0 A','E2 M3 fixed05','E3 M3 top05','E4 M0 fixed05']);q('p').innerHTML=opt([...new Set(d.board.map(x=>x.policy))])
let trade,timer
function table(id,title,rows,cols){let keys=cols.split(' ');q(id).innerHTML='<h2>'+title+'</h2>'+(rows.length?'<table><thead><tr>'+keys.map(k=>'<th>'+k+'</th>').join('')+'</tr></thead><tbody>'+rows.map(x=>'<tr>'+keys.map(k=>'<td class="'+(x[k]<0?'neg':'')+'">'+fmt(x[k])+'</td>').join('')+'</tr>').join('')+'</tbody></table>':'Outside stress coverage')}
function curve(id,v,color){let l=Math.min(...v),h=Math.max(...v);q(id).innerHTML='<small>'+fmt(l)+' – '+fmt(h)+'</small><svg viewBox="0 0 600 150" preserveAspectRatio="none"><polyline fill="none" stroke="'+color+'" stroke-width="2" points="'+v.map((x,i)=>[598*i/Math.max(1,v.length-1),145-140*(x-l)/(h-l||1)].join(',')).join(' ')+'"/></svg>'}
function replay(){
const ctx=document.querySelector('canvas').getContext('2d');ctx.clearRect(0,0,1400,300)
if(!trade){q('info').textContent='No fills';q('clock').textContent='';return}
let n=+q('slider').value,c=trade.bars.slice(0,n),lo=Math.min(...c.map(x=>x[2]),...trade.stop.slice(0,n)),hi=Math.max(...c.map(x=>x[1]),...trade.tp,trade.price)
let w=1240/Math.max(20,n),X=i=>18+(i+.5)*w,Y=v=>275-250*(v-lo)/(hi-lo||1)
function line(i,y,j,v,col){ctx.strokeStyle=col;ctx.beginPath();ctx.moveTo(i,Y(y));ctx.lineTo(j,Y(v));ctx.stroke()}
ctx.font='15px monospace'
for(let [i,v] of [trade.price,...trade.tp].entries()){let col=i?'#5ee3c0':'#65b9ff';line(8,v,1260,v,col);ctx.fillStyle=col;ctx.fillText((i?'TP'+i:'IN')+' '+fmt(v),1264,Y(v))}
c.forEach(([o,h,l,a],i)=>{let col=a>=o?'#42ccac':'#f57691',x=X(i);line(x,h,x,l,col);ctx.fillStyle=col;ctx.fillRect(x-w*.32,Math.min(Y(o),Y(a)),Math.max(1,w*.64),Math.max(1,Math.abs(Y(o)-Y(a))));line(x-w/2,trade.stop[i],x+w/2,trade.stop[i],'#ff5c63')})
ctx.fillStyle='#ff7586';ctx.fillText('SL '+fmt(trade.stop[n-1]),1264,Y(trade.stop[n-1]))
for(let [i,v] of [[0,trade.price],...trade.fills])if(i<n){ctx.fillStyle=v===trade.price&&i===0?'#65b9ff':'#ffcd61';ctx.beginPath();ctx.arc(X(i),Y(v),5,0,7);ctx.fill()}
q('clock').textContent=date(trade.utc+(n-1)*60000)+' UTC · '+n+'/'+trade.bars.length
q('info').textContent='O H L C   '+c.at(-1).join('  ')+'   |   fills '+trade.fills.filter(x=>x[0]<n).map(x=>fmt(x[2])+' @ '+fmt(x[1])).join(' · ')+(n==trade.bars.length?'   |   '+fmt(trade.net)+' USDT':'')
}
function heat(id,title,rows,cols,fn){
 q(id).innerHTML='<h2>'+title+'</h2><table><tr><th></th>'+cols.map(x=>'<th>'+x+'</th>').join('')+'</tr>'+rows.map(a=>'<tr><td>'+a+'</td>'+cols.map(b=>{let v=fn(a,b);return '<td style="background:rgba('+(v<0?'217,66,90':'30,173,149')+','+Math.min(.85,.12+Math.abs(v)*1.9)+')">'+pct(v)+'</td>'}).join('')+'</tr>').join('')+'</table>'
}
function render(){
clearInterval(timer);let e=q('e').value.slice(0,2),p=q('p').value,key=e+'_'+p,rows=d.board.filter(x=>x.entry==e),sel=x=>x.entry==e&&x.policy==p,x=rows.find(sel)
let start=Math.max(0,Math.min(1278,(Date.parse(q('a').value)-first)/day||0)),end=Math.min(1279,Math.max(start+1,1+(Date.parse(q('b').value)-first)/day||1279)),arr=d.curves[key],v=arr.slice(start,end),init=start?arr[start-1]:1000,peak=init,dd=v.map(z=>{peak=Math.max(peak,z);return 100*(1-z/peak)})
q('summary').innerHTML=Object.entries({'Range return':pct(v.at(-1)/init-1),'Range close':fmt(v.at(-1)),'Range DD':pct(Math.max(...dd)/100),'Full trades':x.trades,'Full win rate':pct(x.win),'Full costs':fmt(x.cost)}).map(([k,v])=>'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')
curve('equity',v,'#4dddd0');curve('draw',dd,'#ff879e')
let mon=[],prior=init;v.forEach((z,i)=>{let m=date(first+(start+i)*day).slice(0,7);if(m!=mon.at(-1)?.month)mon.push({month:m,open:prior});mon.at(-1).close=z;mon.at(-1).return=pct(z/mon.at(-1).open-1);prior=z})
q('months').innerHTML='<h2>Monthly returns · selected range</h2><div style="display:grid;grid-template-columns:repeat(6,1fr);gap:4px">'+mon.map(x=>'<div style="padding:6px;background:rgba('+(x.close<x.open?'230,64,88':'30,165,144')+','+Math.min(.9,.1+Math.abs(x.close/x.open-1)*9)+')">'+x.month+'<br>'+x.return+'</div>').join('')+'</div>'
table('policy','Policy · full period',[x],'sl tp hold cap trades trades_month zero_months win')
table('eff','Outcome attribution · full period',[x],'tp_rate sl_rate timeout_rate timeout_net target_atr realized_r')
heat('cost','Stress · cost × latency (min)',[1,1.5,2],[1,2,5],(a,b)=>d.cost.find(y=>sel(y)&&y.cost_scale==a&&y.latency==b).total)
heat('sl','SL × TP · selected hold and cap',[1.5,2],[2,3],(a,b)=>rows.find(y=>y.sl==a&&y.tp==b&&y.hold==x.hold&&y.cap==x.cap).total)
heat('hold','Minutes × cost cap · selected SL and TP',[240,360],[0,.15],(a,b)=>rows.find(y=>y.hold==a&&y.cap==b&&y.sl==x.sl&&y.tp==x.tp).total)
table('fx','Factor contrasts · daily returns, 28d',[...d.main,...d.fx].filter(y=>y.entry==e&&y.unit=='daily_return'&&y.block==28),'factor effect low high')
table('ci','Daily difference vs P00 · 95% intervals',d.stats.filter(sel),'block delta_daily low high raw_p adjusted')
if(p=='P00')q('ci').innerHTML='<h2>P00 · reference portfolio</h2>No difference test against itself.'
table('recent','Recent performance',d.recent.filter(sel),'period trades total dd sharpe')
table('walk','Walk-forward · fold 0 begins Jun 2022',d.timeline.filter(y=>y.entry==e&&y.policy=='walk'),'fold choice switched trades total')
table('compare','Full period · comparison',rows,'policy sl tp hold cap trades total minute_dd sharpe expectancy realized_r mean_hold')
table('rec','Historical examples · P00, P15 and walk-forward',d.rec.filter(y=>y.entry==e),'symbol signal_time policy exit_policy decision entry_reference stop_loss take_profit quantity estimated_cost_r reason')
let list=d.replay[key],old=q('s').value;q('s').innerHTML=opt(list.map(x=>x.symbol));trade=list.find(x=>x.symbol==old)||list[0]
if(trade){q('s').value=trade.symbol;q('slider').max=trade.bars.length;q('slider').value=trade.bars.length}replay();document.body.dataset.ready='yes'}
for(let id of ['e','p','s','a','b'])q(id).onchange=render
q('slider').oninput=replay;q('play').onclick=()=>{clearInterval(timer);if(!trade)return;q('slider').value=1;timer=setInterval(()=>{q('slider').value++;replay();if(+q('slider').value>=trade.bars.length)clearInterval(timer)},60)}
render();if(location.hash=='#test'){for(let id of ['e','p','s']){q(id).selectedIndex=q(id).options.length-1;render()}q('a').value='2025-01-01';render();q('p').value='P15';render();q('slider').value=1;replay();document.body.dataset.test=document.querySelectorAll('article').length}
</script></html>"""
if __name__=='__main__':build()

