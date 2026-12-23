"""Self-contained canvas report from observed V2 bars."""
import json


def render(path,examples):
    payload = json.dumps(examples,allow_nan=False,default=lambda v:v.item())
    path.write_text("""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CryptoML · Volume studies</title>
<style>body{background:#08131f;color:#e5f2ff;font:15px system-ui;margin:3vw}
h1{font-weight:550;margin:.2em 0}select{padding:.65em 1em;background:#163146;color:white;border:1px solid #385168;border-radius:6px;margin:5px}
header{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap}
canvas{width:100%;background:#0d1d2d;border-radius:12px}p,small{color:#adc6dd}b{color:#ffcc72}</style>
<header><div><small>CRYPTOML / V2 / BINANCE SPOT</small><h1>Volume studies</h1></div>
<div><select aria-label="Symbol" id="sym"></select><select aria-label="Timeframe" id="tf"></select></div></header>
<p id="dates"></p><canvas width="1560" height="900"></canvas>
<p><b>◆</b> Volume spike · C = CVD divergence · V = volume divergence · + bullish / − bearish, marked on confirmation.</p>
<p>Horizontal bars approximate the rolling 1m volume profile at the final close. POC in gold, VAH and VAL in blue. H and L mark the nearest high and low volume nodes. Unavailable nodes are omitted. Hover over a bar for UTC details.</p>
<script>const data="""+payload+""";
const S=document.querySelector('#sym'),T=document.querySelector('#tf'),canvas=document.querySelector('canvas'),c=canvas.getContext('2d');
const dates=document.querySelector('#dates'),fmt=v=>Number(v.toPrecision(7)).toString(),date=t=>new Date(t+1).toISOString().slice(0,16).replace('T',' ');
for(let s of new Set(data.map(x=>x.symbol))) S.add(new Option(s,s));
function change(){T.replaceChildren();for(let e of data.filter(x=>x.symbol===S.value))T.add(new Option(e.tf,e.tf));draw()}
function line(x,y,a,b,color,w=1){c.strokeStyle=color;c.lineWidth=w;c.beginPath();c.moveTo(x,y);c.lineTo(a,b);c.stroke()}
function text(t,x,y,color='#afc8dc'){c.fillStyle=color;c.font='17px monospace';c.fillText(t,x,y)}
function draw(hover=-1){
const e=data.find(x=>x.symbol===S.value&&x.tf===T.value);if(!e){dates.textContent='No eligible historical window';return}
const bars=e.bars,x=i=>40+11*i,hi=Math.max(e.base+e.width*e.hist.length,...bars.map(b=>b[2])),lo=Math.min(e.base,...bars.map(b=>b[3])),
y=v=>503-432*(v-lo)/(hi-lo||1),vol=Math.max(1,...bars.map(b=>b[5])),cv=bars.map(b=>b[6]),min=Math.min(...cv),max=Math.max(...cv),cy=v=>844-135*(v-min)/(max-min||1);
c.clearRect(0,0,1560,900);dates.textContent=e.symbol+' · '+e.tf+' · '+date(bars[0][0])+' — '+date(bars.at(-1)[0])+' UTC';
text('PRICE / USDT',30,35);text('PROFILE · '+e.hist.length+' BINS',1150,35);
for(let j=0;j<=5;j++){let v=lo+(hi-lo)*j/5;line(30,y(v),1410,y(v),'#1f3749');text(fmt(v),1420,y(v)+5)}
for(let j=0;j<e.hist.length;j++){let a=e.base+e.width*j;c.fillStyle=a>=e.levels[2]&&a<e.levels[1]?'#337a9b':'#264765';c.fillRect(1150,y(a+e.width),215*e.hist[j]/Math.max(...e.hist),Math.max(1,y(a)-y(a+e.width)-1))}
let names=['POC','VAH','VAL','H+','H−','L+','L−'];
e.levels.forEach((v,j)=>{if(v===null)return;let col=['#ffd06b','#6ac6ff','#6ac6ff','#63dec2','#63dec2','#dd9afc','#dd9afc'][j];line(j<3?30:1150,y(v),1370,y(v),col,j===0?2:1);text(names[j],1372,y(v),col);text(names[j]+' '+fmt(v),1170,580+j*39,col)});
text('VOLUME · '+fmt(vol)+' max',30,556);text('CVD · '+fmt(min)+' to '+fmt(max),30,699);
bars.forEach(([t,o,h,l,k,v,d,sp,bc,sc,bv,sv],i)=>{
let col=k>=o?'#49d7b6':'#ff8089',a=x(i);line(a,y(h),a,y(l),col);c.fillStyle=col;c.fillRect(a-3.5,y(Math.max(o,k)),7,Math.max(1,Math.abs(y(k)-y(o))));c.fillRect(a-3,661-90*v/vol,7,90*v/vol);
if(sp)text('◆',a-5,656-90*v/vol,'#ffd16a');
if(bc||bv)text((bc?'C':'')+(bv?'V':'')+'+',a-8,y(l)+19,'#71f7c1');
if(sc||sv)text((sc?'C':'')+(sv?'V':'')+'−',a-8,y(h)-8,'#ff879c');
if(i)line(x(i-1),cy(cv[i-1]),a,cy(d),'#a594ff',2);
if(i%20===0)text(date(t).slice(5),a,878)
});
if(hover>=0&&hover<bars.length){let b=bars[hover];line(x(hover),48,x(hover),852,'#ddeaff');text(date(b[0])+' UTC  Close '+fmt(b[4])+'  Vol '+fmt(b[5])+'  CVD '+fmt(b[6]),250,35,'white')}
}
S.onchange=change;T.onchange=()=>draw();canvas.onmousemove=e=>draw(Math.round((e.offsetX*1560/canvas.clientWidth-40)/11));canvas.onmouseleave=()=>draw();change()</script></html>""",encoding="utf-8")

