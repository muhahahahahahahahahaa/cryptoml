from .replay import *
from .kernel import tighten

def build(scope):
    r=REPORT/scope;root=ROOT/scope
    def read(n):return pd.read_csv(r/(n+'.csv'))
    def pack(f):return json.loads(f.to_json(orient='records',double_precision=9))
    data=dict(board=pack(read('exit_policy_leaderboard')),cost=pack(read('cost_stress_test')),
              rec=pack(read('recommendation_examples')),curves={},replay={})
    for e in ENTRIES:
        for name,(_,mode,_) in PLANS.items():
            key=e+'_'+name
            b=pd.read_parquet(folder(scope,e,name,BASE)/'daily.parquet')
            data['curves'][key]=b.equity.round(4).tolist()
            l=pd.read_parquet(root/'evaluations'/e/(name+'.parquet'))
            sample=l.sort_values(['fills','activated'],ascending=False).drop_duplicates(['symbol'])
            data['replay'][key]=[]
            for x in sample.itertuples():
                a=int(x.asset);s=int(x.entry);end=int(x.exit)
                z=tape()[a];tick=filters()[a,0]
                ohlc=z[s:end+1,:4]
                if not np.isfinite(ohlc).all():continue
                sl=x.stop;stops=[]
                atr=z[int(x.signal)-1,3]*x.planned_risk/1.5
                for i,high in enumerate(ohlc[:,1]):
                    stops.append(sl)
                    if x.activated and s+i+1>=x.activated:
                        sl=tighten(mode,x.entry_price,x.entry_price-x.stop,sl,high,tick,.0006,atr)
                fills=[[int(getattr(x,f'fill{n}_at'))-s,getattr(x,f'fill{n}_px'),getattr(x,f'fill{n}_qty')] for n in range(1,int(x.fills)+1)]
                tp=[x.target] if mode!=12 else []
                if mode in (8,9,10):
                    tp.extend([np.ceil((x.entry_price+j*(x.entry_price-x.stop))/tick)*tick for j in range(2,4 if mode==9 else 3)])
                data['replay'][key].append(dict(symbol=x.symbol,utc=int(x.entered),price=x.entry_price,stop=stops,
                     tp=tp,fills=fills,bars=ohlc.tolist(),net=x.net,r=x.R))
    html=HTML.replace('__DATA__',json.dumps(data,separators=(',',':'),allow_nan=False)).replace('__SCOPE__',scope)
    atomic(r/'exit_dashboard.html',lambda p:p.write_text(html,encoding='utf8'))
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
</style><header><small>CRYPTOML &nbsp; / &nbsp; EXIT RESEARCH V1 &nbsp; / &nbsp; __SCOPE__</small><h1>Frozen entries · Exit policies</h1>
<p>Spot Long · Development through 30 Nov 2025 UTC · Simulation only · No alternative win probabilities</p></header>
<nav><label>Entry<select id=e></select></label><label>Exit<select id=p></select></label><label>Replay symbol<select id=s></select></label>
<label>Portfolio from<input type=date id=a min=2022-06-01 max=2025-11-30 value=2022-06-01></label><label>Through<input type=date id=b min=2022-06-01 max=2025-11-30 value=2025-11-30></label></nav>
<main><article class=wide id=summary></article><article><h2>Portfolio equity · USDT</h2><div id=equity></div></article><article><h2>Daily drawdown · selected range</h2><div id=draw></div></article>
<article class=wide><h2>Trade replay · one representative fill sequence per symbol</h2>
<small>1m candles · blue entry · red stop · green targets · amber fills · drag to inspect</small>
<canvas width=1400 height=300></canvas><button id=play>Play</button><input id=slider type=range min=1><span id=clock></span><div id=info></div></article>
<article id=months></article><article id=policy></article><article id=eff></article><article id=cost></article><article class=wide id=compare></article><article class=wide id=rec></article></main>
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
function render(){
clearInterval(timer);let e=q('e').value.slice(0,2),p=q('p').value,key=e+'_'+p,rows=d.board.filter(x=>x.entry==e),sel=x=>x.entry==e&&x.policy==p,x=rows.find(sel)
let start=Math.max(0,Math.min(1278,(Date.parse(q('a').value)-first)/day||0)),end=Math.min(1279,Math.max(start+1,1+(Date.parse(q('b').value)-first)/day||1279)),arr=d.curves[key],v=arr.slice(start,end),init=start?arr[start-1]:1000,peak=init,dd=v.map(z=>{peak=Math.max(peak,z);return 100*(1-z/peak)})
q('summary').innerHTML=Object.entries({'Range return':pct(v.at(-1)/init-1),'Range close':fmt(v.at(-1)),'Range DD':pct(Math.max(...dd)/100),'Full trades':x.trades,'Full win rate':pct(x.win),'Full costs':fmt(x.cost)}).map(([k,v])=>'<div><small>'+k+'</small><strong>'+v+'</strong></div>').join('')
curve('equity',v,'#4dddd0');curve('draw',dd,'#ff879e')
let mon=[],prior=init;v.forEach((z,i)=>{let m=date(first+(start+i)*day).slice(0,7);if(m!=mon.at(-1)?.month)mon.push({month:m,open:prior});mon.at(-1).close=z;mon.at(-1).return=pct(z/mon.at(-1).open-1);prior=z})
table('months','Monthly returns · selected range',mon,'month return close')
table('policy','Policy · full period',[x],'trades rejected total minute_dd sharpe win')
table('cost','Cost sensitivity · full period',d.cost.filter(sel),'cost_scale trades total minute_dd cost')
table('eff','Exit efficiency · full period',[x],'mfe mae capture giveback reach_1 reach_2')
table('compare','Stop, target and holding comparisons · full period',rows,'policy trades total minute_dd sharpe expectancy realized_r mean_hold mfe mae')
table('rec','Research examples · execution time',d.rec.filter(y=>y.exit_policy==p&&y.entry_model==q('e').value.split(' ')[1]&&y.entry_policy==q('e').value.split(' ')[2]),'symbol research_decision entry_reference stop_loss tp1 tp2 tp3 position_quantity estimated_cost_r rejection_reason')
let list=d.replay[key],old=q('s').value;q('s').innerHTML=opt(list.map(x=>x.symbol));trade=list.find(x=>x.symbol==old)||list[0]
if(trade){q('s').value=trade.symbol;q('slider').max=trade.bars.length;q('slider').value=trade.bars.length}replay();document.body.dataset.ready='yes'}
for(let id of ['e','p','s','a','b'])q(id).onchange=render
q('slider').oninput=replay;q('play').onclick=()=>{clearInterval(timer);if(!trade)return;q('slider').value=1;timer=setInterval(()=>{q('slider').value++;replay();if(+q('slider').value>=trade.bars.length)clearInterval(timer)},60)}
render();if(location.hash=='#test'){for(let id of ['e','p','s']){q(id).selectedIndex=q(id).options.length-1;render()}q('a').value='2025-01-01';render();q('p').value='half';render();q('slider').value=1;replay();document.body.dataset.test=document.querySelectorAll('article').length}
</script></html>"""
if __name__=='__main__':build(sys.argv[1])

