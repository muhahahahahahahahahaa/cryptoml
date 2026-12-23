"""Single-file offline report with compressed local tables."""
import gzip
import base64
import json
from .engine import atomic


def payload(frames):
    data={}
    for name in ('fold','bins','policies','strategy','deciles'):
        f=frames[name]
        if name=='bins': f=f[f.target!='confidence']
        if name=='strategy': f=f[f.policy.isin(['all','positive'])]
        cols=[k for k in 'experiment variant model fold symbol method target strategy policy log_loss brier ece tp_auc tp_ap rank_ic count mean_prediction observed bin decile n net expected selected coverage tp sl timeout cost'.split() if k in f]
        data[name]=json.loads(f[cols].to_json(orient='split',index=False,double_precision=8))
    return base64.b64encode(gzip.compress(json.dumps(data,separators=(',',':')).encode(),compresslevel=2)).decode()


def build(frames,path):
    raw=payload(frames)
    atomic(path,lambda p:p.write_text(HTML.replace('PAYLOAD',raw),encoding='utf8'))


HTML="""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CryptoML · Calibration lab</title>
<style>
*{box-sizing:border-box}body{background:#080f1c;color:#e9f1ff;margin:3vw;font:14px system-ui}h1{font-size:32px;letter-spacing:-1px}
small,label{color:#93aac8;font-size:12px}b{color:#54e1c2}aside{color:#ffd185;border-left:3px solid;padding:10px;background:#211d19}
nav,main{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px;margin:20px 0}
nav{grid-template-columns:repeat(auto-fit,minmax(134px,1fr))}
select,article{background:#101c2e;border:1px solid #223854;color:inherit;border-radius:10px;padding:12px}
select{width:100%;margin-top:6px}article{padding:20px}h3{margin:0 0 16px}svg{width:100%}
.row{display:grid;grid-template-columns:105px auto 80px;gap:6px;margin:7px 0;align-items:center;font-size:12px}
i{height:9px;border-radius:2px}section{font-size:17px}footer{color:#92a6c4}</style>
<h1>CryptoML <b>/</b> Calibration lab</h1>
<aside>Research only · Overlapping observations · No portfolio returns · Locked holdout excluded · Exploratory filters</aside>
<nav></nav><section>Loading local data…</section><main></main>
<footer>Calibration, rankings and EV buckets describe all candidates. Strategy filters apply to all or positive EV only. Net and EV are fractional returns displayed in %. Cost stress holds signed funding fixed. Δ loss is raw minus method.</footer>
<script>
(async()=>{
let stream=new Blob([Uint8Array.from(atob('PAYLOAD'),c=>c.charCodeAt(0))]).stream().pipeThrough(new DecompressionStream('gzip'))
let data=await new Response(stream).json(),nav=document.querySelector('nav'),main=document.querySelector('main')
for(let t of Object.values(data))t.rows=t.data.map(a=>Object.fromEntries(t.columns.map((k,i)=>[k,a[i]])))
let keys=['experiment','market','direction','variant','model','symbol','fold','method','strategy','policy','target'],s={}
for(let k of keys){let l=document.createElement('label');l.textContent=k.toUpperCase();s[k]=document.createElement('select');l.append(s[k]);nav.append(l);s[k].onchange=render}
function menu(k,values,def){let el=s[k],old=el.value||def;el.replaceChildren(...[...new Set(values)].map(v=>new Option(v,v)));if(values.includes(old))el.value=old;return el.value}
const fmt=x=>x==null?'—':Number(x).toFixed(4),pct=x=>x==null?'—':(100*x).toFixed(4)+'%'
function render(){
 let rows=data.fold.rows.map(x=>({...x,market:x.variant.split('_')[0],direction:x.variant.split('_').pop()})),f=rows,a={}
 for(let k of keys.slice(0,8)){a[k]=menu(k,f.map(x=>x[k]),({model:'catboost',symbol:'ALL',experiment:'primary',method:'raw'})[k]);f=f.filter(x=>x[k]==a[k])}
 let match=(x,skip='')=>Object.keys(a).every(k=>k==skip||!(k in x)||x[k]==a[k])
 let st=data.strategy.rows.filter(x=>match(x)),strategy=menu('strategy',['baseline',...st.map(x=>x.strategy)])
 let p=strategy=='baseline'?data.policies.rows.filter(x=>match(x)):st.filter(x=>x.strategy==strategy)
 let policy=menu('policy',p.map(x=>x.policy),'positive'),r=p.find(x=>x.policy==policy),m=f[0]
 document.querySelector('section').innerHTML='Selected <b>'+r.selected+'</b> · Net <b>'+pct(r.net)+'</b> · EV '+pct(r.expected)+' · Log loss '+fmt(m.log_loss)+' · ECE '+fmt(m.ece)+' · Rank IC '+fmt(m.rank_ic)
 main.innerHTML=''
 function card(title,html){main.insertAdjacentHTML('beforeend','<article><h3>'+title+'</h3>'+html+'</article>')}
 function bars(title,pairs,format=pct){let max=Math.max(1e-12,...pairs.map(x=>Math.abs(x[1])))
 card(title,pairs.map(([k,x])=>'<div class=row><span>'+k+'</span><i style="width:'+100*Math.abs(x)/max+'%;background:'+(x<0?'#ff827f':'#52dac0')+'"></i><span>'+format(x)+'</span></div>').join(''))}
 let target=menu('target',['TP_FIRST','SL_FIRST','TIMEOUT']);let bins=data.bins.rows.filter(x=>x.target==target&&match(x,'method')),b=bins.filter(x=>x.method==a.method)
 let line=(method,color)=>'<polyline fill="none" stroke="'+color+'" stroke-width="2" points="'+bins.filter(x=>x.method==method&&x.count).map(x=>[x.mean_prediction*260,180-x.observed*180].join(',')).join(' ')+'"/>'
 card(target+' reliability','<svg viewBox="-5 -5 270 190"><path d="M0 180L260 0" stroke="#42648c"/>'+line('raw','#ffad61')+line(a.method,'#58e6c9')+'</svg><small>0 → 1 · predicted / observed · orange raw · teal selected</small>')
 bars(target+' distribution',b.map(x=>[x.bin*10+'–'+(x.bin+1)*10+'%',x.count]),String)
 bars('Expected vs realized',[['EV',r.expected],['Realized',r.net]])
 bars('EV deciles · realized',data.deciles.rows.filter(x=>match(x)).map(x=>['D'+x.decile,x.net]))
 bars('Coverage → net',p.map(x=>[x.policy+' '+Math.round(100*x.coverage)+'%',x.net]))
 bars('Outcomes',[['TP',r.tp],['SL',r.sl],['Timeout',r.timeout]])
 for(let k of ['model','symbol','fold'])bars(k+' · log loss',rows.filter(x=>match(x,k)).map(x=>[x[k],x.log_loss]),fmt)
 let group=strategy=='baseline'?data.policies.rows:data.strategy.rows.filter(x=>x.strategy==strategy)
 bars('Fold stability · net',group.filter(x=>x.policy==policy&&match(x,'fold')).map(x=>[x.fold,x.net]))
 bars('Cost sensitivity',[.5,1,1.5,2].map(x=>[x+'×',r.net==null?null:r.net+(1-x)*r.cost]))
 let methods=rows.filter(x=>match(x,'method')),raw=methods.find(x=>x.method=='raw')
 card('Δ log loss · method heatmap',methods.map(x=>{let v=raw.log_loss-x.log_loss;return '<div style="padding:10px;background:rgba('+(v>=0?'34,196,160':'246,91,94')+','+Math.min(1,.1+Math.abs(v)*30)+')">'+x.method+' '+fmt(v)+'</div>'}).join(''))
}
render()
})().catch(e=>document.querySelector('section').textContent=e)
</script>"""

if __name__=='__main__':
    import argparse
    import pandas as pd
    from .engine import REPORT
    parser=argparse.ArgumentParser()
    parser.add_argument('--scope',choices=['pilot','full'],required=True)
    folder=REPORT/parser.parse_args().scope
    names=dict(fold='calibration_fold_metrics',bins='calibration_probability_bins',
               policies='signal_policy_comparison',strategy='strategy_ev_comparison',deciles='ev_deciles')
    build({k:pd.read_csv(folder/(v+'.csv')) for k,v in names.items()},folder/'calibration_dashboard.html')

