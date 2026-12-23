"""Self-contained report. No CDN or external scripts."""
from .train import *

def build(scope='full'):
    r=REPORT/scope
    def read(name):
        return pd.read_csv(r/(name+'.csv'))
    def pack(f):
        return json.loads(f.to_json(orient='records',double_precision=7))
    import json
    m=read('fold_metrics')
    b=read('portfolio_comparison')
    z=read('feature_stability')
    data=dict(metrics=pack(m),board=pack(b),monthly=pack(read('monthly_returns')),recent=pack(read('recent_performance')),
        calibration=pack(read('calibration_curves')),regime=pack(read('market_regime_performance')),
        stability=pack(z.groupby(['model','fold'])[['jaccard','missing_train','missing_now']].mean().reset_index()),
        drift=pack(read('prediction_drift')),coverage=pack(read('signal_coverage')))
    if scope=='full':
        data['leaders']=pack(read('model_leaderboard'))
        data['stats']=pack(read('statistical_validation'))
    html=HTML.replace('__DATA__',json.dumps(data,allow_nan=False).replace('</','<\\/')).replace('__SCOPE__',scope)
    atomic(r/'retraining_dashboard.html',lambda p:p.write_text(html,encoding='utf8'))
HTML="""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>CryptoML / Retraining V2</title><style>
body{margin:0;background:#101920;color:#e0edf2;font:14px system-ui}header,nav,main{max-width:1450px;margin:auto;padding:18px}
header{padding-bottom:0}h1{font-size:29px;margin:4px 0}small,th{color:#94c3d4}nav{position:sticky;top:0;background:#101920;z-index:1}
select{margin-right:18px;padding:9px;background:#244352;color:white;border:1px solid #498295;border-radius:6px}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,540px),1fr));gap:16px}
article{background:#192a35;border:1px solid #284552;border-radius:12px;padding:18px;overflow:auto;max-height:410px}
h2{font-size:16px;margin:0 0 15px}table{width:100%;border-collapse:collapse;font:12px monospace;text-align:right}
td,th{padding:7px;border-bottom:1px solid #304855}th{background:#192a35;position:sticky;top:-18px}
.grid{display:grid;grid-template-columns:repeat(6,1fr);gap:4px}.grid div{padding:7px;border-radius:4px;text-align:center}
svg{width:100%;height:170px}label{margin-right:8px}p{color:#a3c1ce}
</style><header><small>CRYPTOML &nbsp; / &nbsp; SPOT LONG &nbsp; / &nbsp; __SCOPE__</small>
<h1>Retraining research V2</h1><p>15 min decisions · 1 min execution · UTC · Development only · Returns shown as fractions unless marked %</p></header>
<nav><label>Model</label><select id=model></select><label>Policy</label><select id=policy></select><label>Class</label><select id=label><option>tp<option>sl<option>timeout</select></nav><main></main>
<script>const d=__DATA__, q=s=>document.querySelector(s), root=q('main'),model=q('#model'),policy=q('#policy'),label=q('#label');
const options=a=>[...new Set(a)].map(x=>'<option>'+x+'</option>').join('');
model.innerHTML=options(d.board.map(x=>x.model))
const fmt=x=>x==null?'—':typeof x=='number'?Number(x.toPrecision(5)):x
function table(a,n){if(!a.length)return '<p>Unavailable for this selection</p>';let cols=n.split(' ');return '<table><thead><tr>'+cols.map(k=>'<th>'+k+'</th>').join('')+'</tr></thead><tbody>'+a.map(x=>'<tr>'+cols.map(k=>'<td>'+fmt(x[k])+'</td>').join('')+'</tr>').join('')+'</tbody></table>'}
function card(title,body){root.insertAdjacentHTML('beforeend','<article><h2>'+title+'</h2>'+body+'</article>')}
function line(a,k){let v=a.map(x=>x[k]);if(!v.length)return '';let lo=Math.min(...v),hi=Math.max(...v);return '<small>'+fmt(lo)+' – '+fmt(hi)+'</small><svg viewBox="0 0 500 160" preserveAspectRatio="none"><polyline fill="none" stroke="#62dbbe" stroke-width="2" points="'+v.map((x,i)=>(5+i*490/Math.max(v.length-1,1))+','+(150-140*(x-lo)/(hi-lo||1))).join(' ')+'"/></svg><p>'+a[0].month+' — '+a.at(-1).month+'</p>'}
function render(reset=false){
let m=model.value,by=x=>x.model==m;if(reset){let old=policy.value;policy.innerHTML=options(d.board.filter(by).map(x=>x.policy));if([...policy.options].some(x=>x.value==old))policy.value=old}
let match=x=>by(x)&&x.policy==policy.value,a=d.monthly.filter(match),f=d.metrics.filter(by);root.innerHTML=''
card('Common windows · classification and regression',table(d.leaders||f,'model method folds loss sd delta brier r_mae r_rank net_mae net_rank'))
card('Baseline vs retraining · '+policy.value,table(d.board.filter(x=>x.policy==policy.value&&x.cost_scale==1&&x.latency==1),'model trades total max_dd sharpe cost final'))
card('Month-end equity · USDT',line(a,'equity'));card('Monthly peak drawdown · daily marks',line(a,'dd'))
card('Trades per month',line(a,'trades'));card('Monthly returns','<div class=grid>'+a.map(x=>'<div style="background:'+(x.total>0?'#16604e':x.total<0?'#813b50':'#32434e')+'">'+x.month+'<br>'+(100*x.total).toFixed(2)+'%</div>').join('')+'</div>')
card('Distribution of predicted net R',table(f,'fold method r_mean r_sd r_q05 r_q95 r_actual r_spearman'))
let cal=d.calibration.filter(x=>by(x)&&x.label==label.value&&x.method=='logistic'&&x.count>0),last=cal.at(-1)?.fold
cal=cal.filter(x=>x.fold==last)
card('Calibration · '+label.value+' · '+(last||'unavailable'),(cal.length?'<svg viewBox="0 0 200 200"><path d="M0 200L200 0" stroke="#789"/><polyline fill="none" stroke="#55ebcc" points="'+cal.map(x=>[200*x.mean_prediction,200-200*x.observed].join(',')).join(' ')+'"/></svg>':'')+table(cal,'bin count mean_prediction observed'))
card('Model stability and missing inputs',table(d.stability.filter(by),'fold jaccard missing_train missing_now'))
card('Feature and score drift',table(d.drift.filter(x=>by(x)&&x.variable),'fold variable psi ks wasserstein'))
card('Prediction coverage',table(d.coverage.filter(by),'fold method clock valid unresolved'))
card('Cost and latency sensitivity',table(d.board.filter(match),'cost_scale latency signals trades total max_dd final'))
card('Regime attribution · USDT',table(d.regime.filter(match),'axis state trades pnl mean_r'))
card('Recent results',table(d.recent.filter(match),'period signals trades total max_dd sharpe zero_months'))
card('Paired uncertainty vs M0',table((d.stats||[]).filter(x=>by(x)&&(x.policy==policy.value||x.policy=='logistic')),'policy block improvement low high adjusted'))
document.body.dataset.ready='yes'}
model.onchange=()=>render(true);policy.onchange=label.onchange=()=>render();render(true)
if(location.hash=='#test'){for(let x of [model,policy,label]){x.selectedIndex=x.options.length-1;x.onchange()}document.body.dataset.test=root.children.length}
</script></html>"""
if __name__=='__main__':build(sys.argv[1])

