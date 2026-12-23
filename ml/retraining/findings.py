"""Summarize measured effects without selecting a trading winner."""
from .train import *
def write():
    root=ROOT/'full';r=REPORT/'full'
    def read(name):return pd.read_csv(r/(name+'.csv'))
    m=read('model_leaderboard')
    l=m[m.method=='logistic'].set_index('model')
    c=read('portfolio_comparison')
    z=read('recent_performance')
    reg=read('market_regime_performance')
    stat=read('statistical_validation')
    sig=stat[stat.metric=='loss_reduction'].groupby('model').agg(p=('adjusted','max'),low=('low','min'))
    successes=sig[(sig.p<.05)&(sig.low>0)].index.tolist()
    def text(f):return '\n\n```\n'+f.round(6).to_string(index=False)+'\n```\n'
    out=['# CryptoML V2 · хөгжүүлэлтийн үр дүн','2022-06-01–2025-11-30 UTC. Зөвхөн Spot Long. Өгөөжийг бутархайгаар тэмдэглэв. Сонголт хийхэд хаалттай өгөгдөл ашиглаагүй.',
      '1. M0-той харьцуулсан долоон үеийн логарифм алдаа. Сөрөг delta нь сайжрал. Хоёр блокийн засварласан шалгалтыг давсан загвар '+(', '.join(successes) or 'байхгүй')+'.'+text(l.reset_index()),
      '2. Үе хоорондын логарифм алдааны стандарт хазайлтаар хамгийн бага хэлбэлзэлтэй нь '+l.sd.idxmin()+'. Энэ нь ашиг тогтвортой гэсэн дүгнэлт өгөхгүй.',
      f'3. M4-ийн M0-оос зөрсөн дундаж алдаа {l.loc["M4","delta"]:+.6f}. Өмнөх жил бүрийн жинг 50% бууруулсан.',
      '4. Сүүлийн 30 хоногийн дээд 1% дүрмээр сонгосон арилжаа. R24 нь цэвэр R, N24 нь цэвэр өгөөж таамаглана.'+text(c[(c.policy=='top1')&(c.latency==1)&(c.cost_scale==1)][['model','trades','realized_r','total','max_dd','sharpe']]),
      '5. 2025 оны 1–11 сарын дохио ба биелэлт.'+text(z[(z.period=='2025')&z.policy.isin(['B','top1'])][['model','policy','signals','trades','zero_months','total']]),
      '6. Зардлын мэдрэмж. Үндсэн дохио тогтмол, биелэлтийн зардал өөрчлөгдөнө.'+text(c[(c.policy=='top1')&(c.latency==1)][['model','cost_scale','total','cost','max_dd']]),
      '7. Сүүлийн 6, 12, 24 сар.'+text(z[z.period.isin(['last6','last12','last24'])&z.policy.isin(['B','top1'])][['model','policy','period','trades','total','max_dd']]),
      '8. 1.5 ATR эрсдэлийн зай 1%-иас бага болон их үед top1 арилжааны ашиг, алдагдал. Тусдаа портфелийн симуляци биш.'+text(reg[(reg.policy=='top1')&(reg.axis=='volatility')][['model','state','trades','pnl','mean_r']]),
      '9. TP/SL өөрчилсөн туршилт энд ороогүй. Илүү сайн ангилал дангаараа динамик TP/SL-ийн үр дүнг батлахгүй.',
      '10. Эцэслэхийг санал болгохгүй. Бүх бодлого нэг хөгжүүлэлтийн түүх дээр шалгагдсан. Дахин сургасан загварын баталгаажуулах шалгуур нь ангиллын алдаа. Арилжааны үр дүн хайгуулын шинжтэй.',
      f'Нийт {len(c)} портфель. {len(stat)} статистик шалгалт. Сургалтын ажил {load(root/"trained.json")["seconds"]:.0f} секунд. Тасалдсан бол энэ нь сүүлчийн ажиллуулалтын хугацаа.',
      'V1-ийн 20 ангилагдаагүй арилжааны 6-д 24 цагийн түүх хүрээгүй, 14-т харьцуулах үнэ дутсан. Дэлгэрэнгүйг audit/unknown_trades.csv файлаас үзнэ.']
    atomic(r/'FINDINGS.md',lambda p:p.write_text('\n\n'.join(out),encoding='utf8'))
