import json
import pandas as pd

def html(tables,pilot,complete):
    lead,folds,_,cm,bins,_,imp,_,matched,res,_=tables
    tags=["experiment_id","variant","model_name","fold_id"]
    top=[]
    if len(imp):
        top=imp.sort_values("importance",ascending=False).groupby(tags).head(10).to_dict("records")
        avg=imp.groupby(tags[:3]+["feature"]).importance.mean().reset_index().assign(fold_id="pooled")
        top+=avg.sort_values("importance",ascending=False).groupby(tags).head(10).to_dict("records")
    def records(f):
        return json.loads(f.to_json(orient="records",double_precision=8))
    data=dict(rows=records(pd.concat([lead,folds],ignore_index=True)),cm=records(cm),
        bins=records(bins[bins.scheme=="fixed"]),imp=records(pd.DataFrame(top)),matched=records(matched),
        resources=records(res))
    title="BTCUSDT pilot only" if pilot else ("Development OOF" if complete else "Partial development run")
    return PAGE.replace("__TITLE__",title).replace("__DATA__",json.dumps(data,separators=(",",":")))

PAGE="""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>CryptoML · __TITLE__</title><style>
body{background:#0a1523;color:#e7edf8;font:15px system-ui;max-width:1280px;margin:auto;padding:20px}
article{border:1px solid #2d4056;background:#122336;padding:16px;border-radius:12px;overflow:auto}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(470px,100%),1fr));gap:12px}
select{background:#1a3048;color:white;border:1px solid #3b5c79;border-radius:5px;padding:8px;margin:4px}
label{display:inline-block}table{width:100%;font-size:13px;text-align:right}td,th{padding:5px;border-bottom:1px solid #273d51}
td:first-child,th:first-child{text-align:left}h2{font-size:17px}b{color:#51dec0}p,small{color:#b1c6dd}svg{width:100%}
</style><h1>CryptoML · __TITLE__</h1><p>Closed 15m signals · validation only · uncalibrated probabilities · no trading decisions</p>
<div id="filters"></div><p id="support"></p><main>
<article><h2>Log loss &amp; Brier · lower is better</h2><div id="board"></div></article>
<article><h2>Reliability · observed against predicted</h2><div id="plot"></div><small>TP teal · SL coral · timeout gold. Dashed diagonal indicates agreement. Bins without observations are omitted.</small></article>
<article><h2>Actual rows × predicted columns</h2><div id="matrix"></div></article>
<article><h2>Chronological validation</h2><div id="time"></div><p id="stability"></p></article>
<article><h2>Top features · model-wide</h2><div id="features"></div></article>
<article><h2>Training resources · model-wide</h2><div id="resources"></div><h2>Technical minus enriched loss · all symbols</h2><div id="paired"></div></article></main>
<script>
const data=__DATA__,el=k=>document.getElementById(k),names=['experiment_id','market','direction','variant','symbol','model_name','fold_id'],ui={};
for(let r of data.rows){let z=r.variant.split('_');r.market=z[0];r.direction=z.at(-1)}
for(let k of names){let a=document.createElement('label');a.textContent=k.replace('_',' ');let u=ui[k]=document.createElement('select');a.append(u);el('filters').append(a);u.onchange=draw}
const fmt=x=>x==null?'NA':typeof x==='number'?Number(x.toFixed(5)):x;
function table(k,heads,rows){el(k).innerHTML=rows.length?'<table><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+r.map(x=>'<td>'+fmt(x)+'</td>').join('')+'</tr>').join('')+'</table>':'Unavailable for this selection'}
function draw(){
 let rows=data.rows;
 for(let k of names){
 let options=[...new Set(rows.map(r=>r[k]))],u=ui[k],old=u.value;u.innerHTML='';
 for(let v of options)u.add(new Option(v,v));if(options.includes(old))u.value=old;else u.value=options[0];
 rows=rows.filter(r=>r[k]===u.value)
 }
 let a=rows[0],match=(r,ignore=[])=>['experiment_id','variant','symbol','model_name','fold_id'].every(k=>ignore.includes(k)||r[k]===a[k]);
 el('support').textContent='Validation rows '+a.n+' · log loss '+fmt(a.log_loss)+' · Brier '+fmt(a.brier)+' · top ECE '+fmt(a.ece);
 table('board',['Model','Loss','Brier','Δ vs prior'],data.rows.filter(r=>match(r,['model_name'])).sort((a,b)=>a.log_loss-b.log_loss).map(r=>[r.model_name,r.log_loss,r.brier,r.log_loss_improvement]));
 let series=['TP_FIRST','SL_FIRST','TIMEOUT'],svg='<svg viewBox="0 0 450 230"><path d="M115 8V210H315M115 210L315 10" fill="none" stroke="#8da3bf" stroke-dasharray="4 4"/><g fill="#bccddd"><text x="98" y="216">0</text><text x="310" y="226">1</text><text x="98" y="15">1</text></g>';
 for(let r of data.bins.filter(r=>match(r)&&r.count>0))svg+='<circle cx="'+(115+200*r.mean_prediction)+'" cy="'+(210-200*r.observed)+'" r="4" fill="'+['#44d6be','#ff8178','#f5c067'][series.indexOf(r.label)]+'"><title>'+r.label+' n='+r.count+' predicted='+fmt(r.mean_prediction)+' observed='+fmt(r.observed)+'</title></circle>';
 el('plot').innerHTML=svg+'</svg>';
 table('matrix',['Actual',...series],data.cm.filter(r=>match(r)).map(r=>[r.actual,...series.map(k=>r[k])]));
 let z=data.rows.filter(r=>match(r,['fold_id']));
 table('time',['Fold','N','Loss','Brier','ECE'],z.filter(r=>r.fold_id!=='pooled').map(r=>[r.fold_id,r.n,r.log_loss,r.brier,r.ece]));
 let p=z.find(r=>r.fold_id==='pooled');el('stability').textContent='Wins '+p.wins+'/'+p.folds+' · median '+fmt(p.median)+' · worst '+fmt(p.worst)+' · SD '+fmt(p.sd);
 table('features',['Feature','Relative importance'],data.imp.filter(r=>match(r,['symbol'])).map(r=>[r.feature,r.importance]));
 table('resources',['Fold','Train rows','Train s','Peak MiB'],data.resources.filter(r=>match(r,['symbol','fold_id'])&&(a.fold_id==='pooled'||r.fold_id===a.fold_id)).map(r=>[r.fold_id,r.train,r.training_seconds,r.peak_mib]));
 table('paired',['Experiment','N','Δ loss'],data.matched.filter(r=>r.variant.endsWith(a.direction)&&a.market==='futures'&&r.fold_id===a.fold_id&&r.model_name===a.model_name).map(r=>[r.experiment_id,r.n,r.log_loss_improvement]))
}draw()
</script>"""
