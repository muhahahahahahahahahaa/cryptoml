"use strict";
const $=id=>document.getElementById(id);
const names={dummy:"DummyClassifier",logistic:"Logistic Regression",lightgbm:"LightGBM",xgboost:"XGBoost",catboost:"CatBoost"};
const markets={spot_long:"Spot Long",futures_technical_long:"Futures Technical Long",futures_technical_short:"Futures Technical Short",futures_enriched_long:"Futures Enriched Long",futures_enriched_short:"Futures Enriched Short"};
const phases={primary:"Primary",matched:"Matched",weighted:"Uniqueness weighted"};
const models=Object.keys(names), variants=Object.keys(markets), unknown="Unknown";
let r={},p={},keys=[],current=null,errors=new Set();
const has=Number.isFinite, now=()=>Date.now()/1000;
const fixed=(x,n=4)=>has(x)?x.toFixed(n):unknown;
const pct=x=>has(x)?fixed(x,1)+"%":unknown;
const gb=x=>has(x)?fixed(x/1073741824,1)+" GiB":unknown;
const clock=t=>has(t)?new Date(t*1000).toLocaleString("en-GB",{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"}):unknown;
function duration(t){
 if(!has(t))return unknown;
 t=Math.max(0,Math.round(t));
 return t>=86400?Math.floor(t/86400)+"d "+Math.floor(t%86400/3600)+"h":t>=3600?Math.floor(t/3600)+"h "+Math.floor(t%3600/60)+"m":t>=60?Math.floor(t/60)+"m "+t%60+"s":t+"s";
}
const line=(a,b)=>'<div class="line"><span>'+a+'</span><span>'+b+'</span></div>';
const track=(v,c="")=>'<div class="track '+(c==="big"?"big":"")+'"><div class="bar '+c+'" style="width:'+Math.min(100,Math.max(0,v))+'%"></div></div>';
const stat=(a,b,v,c="")=>'<div class="stat"><div>'+a+'<span>'+b+'</span></div>'+track(v,c)+'</div>';
const table=(headers,rows)=>'<table><thead><tr>'+headers.map(v=>'<th>'+v+'</th>').join("")+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join("")+'</tr>').join("")+'</tbody></table>';
const sensor=(label,value,sub)=>'<div class="sensor"><span>'+label+'</span><strong>'+value+'</strong><span>'+sub+'</span></div>';
function describe(k){
 if(!k)return unknown;
 const [phase,v,f,m]=k.split("/");
 return names[m]+" · "+markets[v]+" · "+f+" · "+phases[phase];
}
function historyChart(points,ceiling){
 if(points.length<2)return "<p>Waiting for samples…</p>";
 const first=points[0][0],last=points.at(-1)[0],span=Math.max(1,last-first);
 let svg='<svg viewBox="0 0 600 140" preserveAspectRatio="none">';
 for(let y of [6,38,70,102,134])svg+='<path stroke="#293750" d="M0 '+y+'H600"/>';
 for(let i=1;i<points[0].length;i++){
  const color=i===1?"#00E5A0":"#738BFF";
  const path=points.map(row=>(600*(row[0]-first)/span).toFixed(1)+","+(134-128*row[i]/ceiling).toFixed(1)).join(" ");
  svg+='<polygon points="0,134 '+path+' 600,134" fill="'+color+'" opacity=".055"/><polyline points="'+path+'" fill="none" stroke="'+color+'" stroke-width="2" vector-effect="non-scaling-stroke"/>';
 }
 return svg+'</svg><div class="axis"><span>'+clock(first)+'</span><span>'+clock(last)+'</span></div>';
}
function group(labels,column,id){
 $(id).innerHTML=Object.entries(labels).map(([k,label])=>{
  const items=keys.filter(x=>x.split("/")[column]===k),done=items.filter(x=>p.states[x]==="done").length;
  return stat(label,done+" / "+items.length+" · "+(items.length-done)+" left",100*done/items.length,column===1?"blue":"");
 }).join("");
}
function timeline(){
 const phase=$("phase").value;
 const list=keys.filter(k=>k.startsWith(phase+"/")),dates=[...new Set(list.map(k=>k.split("/")[2]))].sort();
 let html='<table><tr><th>Dataset / model</th>'+dates.map(f=>'<th>'+f+'</th>').join("")+'</tr>';
 for(const v of variants){
  const group=list.filter(k=>k.split("/")[1]===v);
  if(!group.length)continue;
  html+='<tr class="group"><td>'+markets[v]+'</td><td colspan="'+dates.length+'">'+group.filter(k=>p.done[k]).length+' / '+group.length+'</td></tr>';
  for(const m of models){
   if(!group.some(k=>k.endsWith("/"+m)))continue;
   html+='<tr><td>'+names[m]+'</td>'+dates.map(f=>{
    const k=[phase,v,f,m].join("/"),kind=k===current?"estimated":p.states[k]||"none";
    return '<td><span class="box '+kind+'" title="'+describe(k)+' · '+kind+'"></span></td>';
   }).join("")+'</tr>';
  }
 }
 $("timeline").innerHTML=html+'</table>';
}
function leaderboard(){
 const v=$("view").value,groups={};
 for(const [k,m] of Object.entries(p.done)){
  let [phase,variant,fold,model]=k.split("/");
  if(phase==="primary" && (v==="all"||v===variant)){
   (groups[variant+fold]??={})[model]=m;
  }
 }
 const common=Object.values(groups).filter(g=>models.every(m=>g[m]&&g[m].validation_hash===g.dummy.validation_hash&&g[m].train_hash===g.dummy.train_hash));
 const mean=(m,key)=>common.length&&common.every(g=>has(g[m][key]))?common.reduce((total,g)=>total+g[m][key],0)/common.length:null;
 $("scope").textContent=common.length+" common dataset-folds · all five models on identical rows";
 const sorted=models.slice().sort((a,b)=>mean(a,"log_loss")-mean(b,"log_loss"));
 const max=Math.max(...models.map(m=>mean(m,"log_loss")||0),.0001);
 $("loss").innerHTML='<div class="lossbars">'+sorted.map(m=>stat(names[m],fixed(mean(m,"log_loss")),100*(mean(m,"log_loss")||0)/max,"blue")).join("")+'</div>';
 $("scores").innerHTML=table(["Model","Folds","Log loss ↓","Δ vs prior","Brier ↓","Accuracy","Balanced accuracy","Macro F1","ROC-AUC"],sorted.map(m=>[
  names[m],common.length,fixed(mean(m,"log_loss")),common.length?fixed(mean("dummy","log_loss")-mean(m,"log_loss")):unknown,
  ...["brier","accuracy","balanced_accuracy","macro_f1","roc_auc"].map(k=>fixed(mean(m,k)))
 ]));
}
function progress(){
 if(!p.states)return;
 keys=Object.keys(p.states);
 const rows=Object.values(p.done),n=rows.length,total=keys.length,rate=n/total*100;
 $("progress").innerHTML='<div><span class="percent">'+fixed(rate,2)+'%</span> '+n+' / '+total+' runs</div>'+track(rate,"big")+
 '<div class="facts">'+[[n,"Verified"],[total-n,"Remaining"],[p.failed,"Failed"],[p.invalid,"Invalid"]].map(([v,k])=>'<div><strong>'+v+'</strong><span>'+k+'</span></div>').join("")+'</div>';
 $("refresh").textContent="Scanned "+clock(p.scanned);
 group(phases,0,"phases");group(names,3,"models");group(markets,1,"datasets");
 $("phases").insertAdjacentHTML("afterend",""); 
 $("progress").insertAdjacentHTML("beforeend",'<p>Excluded from totals · '+(p.extra.pilot||0)+' pilot · '+(p.extra.pilot_invalid||0)+' invalid pilot · '+(p.extra.other||0)+' other</p>');
 const top=Math.max(1,...Object.values(p.durations));
 $("duration").innerHTML=models.map(m=>stat(names[m],duration(p.durations[m]),100*(p.durations[m]||0)/top,"blue")).join("");
 $("history").innerHTML=historyChart(rows.sort((a,b)=>a.time-b.time).map((a,i)=>[a.time,i+1]),Math.max(n,1));
 $("events").innerHTML=table(["Event","Time","Experiment","Dataset","Fold","Model","Fit duration"],p.events.map(([t,type,k])=>{
  const [phase,v,f,m]=k.split("/");
  return ['<span class="'+(type==="invalid"?"warn":type)+'">'+type+'</span>',clock(t),phases[phase],markets[v],f,names[m],duration(p.done[k]?.training_seconds)];
 }));
 leaderboard();session();
}
function session(){
 const live=r.status==="Running"&&!r.error&&!errors.has("resources");
 $("status").textContent=live?"Running":errors.has("resources")||r.error?unknown:r.status||unknown;
 $("status").className="pill "+(live?"live":"warn");
 $("pid").textContent=live?"PID "+r.pid:"";
 if(!p.states)return;
 current=live&&p.states[r.current]==="pending"?r.current:null;
 const rows=Object.entries(p.done).sort((a,b)=>b[1].time-a[1].time),[key,last]=rows[0]||[];
 const elapsed=live?Math.max(0,now()-r.started):null;
 const recent=rows.filter(([,m])=>m.time>=r.started);
 const rate=live&&elapsed>0?recent.length*3600/elapsed:null;
 const eta=p.estimate,round=t=>Math.ceil(t/3600)*3600;
 $("session").innerHTML=line("Process start",live?clock(r.started):unknown)+line("Session elapsed",duration(elapsed))+
 line("Current · estimated",'<em>'+describe(current)+'</em>')+line("Last verified",describe(key))+
 line("Last checkpoint",last?clock(last.time)+" · "+duration(now()-last.time)+" ago":unknown)+
 line("Last fit",duration(last?.training_seconds))+line("Session throughput",has(rate)?fixed(rate,2)+" runs/h":unknown)+
 line("Estimated work",eta?duration(round(eta[0]))+" – "+duration(round(eta[1])):unknown)+
 line("Estimated finish",live&&eta&&eta[1]?clock(round(now()+eta[0]))+" – "+clock(round(now()+eta[1])):unknown)+
 '<p>Based on observed fit order and training sizes. Includes the unfinished run in full. Excludes known downtime.</p>';
 timeline();
}
function hardware(){
 let a=r.ram,d=r.disk,g=r.gpu;
 $("hardware").innerHTML=sensor("System CPU",pct(r.cpu),"CPU temp · "+(has(r.temperature)?r.temperature+"°C":unknown))+
 sensor("Training CPU",pct(r.process_cpu),"100% per logical core")+
 sensor("RAM used",gb(a?.[0]),gb(a?.[2])+" available / "+gb(a?.[1]))+
 sensor("Training RAM",gb(r.rss),"Resident memory")+
 sensor("Disk free",gb(d?.[2]),gb(d?.[0])+" used · "+(d?pct(100*d[0]/d[1]):unknown))+
 sensor("GPU",pct(g?.[0]),g?g[1]+" / "+g[2]+" MiB":unknown);
 $("system").innerHTML=historyChart(r.history||[],100);
 session();
}
async function update(key,interval){
 try{
  const res=await fetch("/api/"+key,{cache:"no-store",signal:AbortSignal.timeout(10000)});
  if(!res.ok)throw Error();
  const data=await res.json();
  if(data.error)throw Error();
  errors.delete(key);
  if(key==="progress"){p=data;progress()}else{r=data;hardware()}
 }catch{errors.add(key);session()}
 $("notice").textContent=errors.size?"Waiting for "+[...errors].join(" and ")+". Last snapshot may be stale.":p.scanned&&!p.signature?"Waiting for a valid experiment manifest.":"";
 setTimeout(()=>update(key,interval),interval);
}
$("view").innerHTML='<option value="all">All datasets</option>'+variants.map(v=>'<option value="'+v+'">'+markets[v]+'</option>').join("");
$("view").onchange=leaderboard;$("phase").onchange=timeline;
setInterval(()=>$("clock").textContent=new Date().toLocaleTimeString(),1000);
update("resources",5000);update("progress",15000);
