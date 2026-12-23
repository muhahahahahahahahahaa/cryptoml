"""Summarize only fully computed development reports in Mongolian."""
from .common import path,atomic,require
import pandas as pd

def findings():
    root,r=path('full')
    def read(name):
        return pd.read_csv(r/(name+'.csv'))
    rec=read('recent_performance')
    year=rec[rec.period=='2025'].set_index('name')
    base=year.loc['B']
    m=read('monthly_signal_coverage')
    b=m[(m.plan=='B')&(m.symbol=='ALL')&(m.year==2025)]
    late=b[b.month>='2025-04']
    require(len(b)==11 and base.trades==b.executed.sum(),'B totals')
    def show(x):
        return ', '.join(f'{k} {v.total_return:+.2%} ({int(v.trades)})' for k,v in x.iterrows())
    lines=['# Strategy Validation V1 — судалгааны дүн','',
        '2025 оны үзүүлэлтүүд 1–11 сарыг хамарна. Бүх хугацааг UTC-аар тооцов. Хаалттай өгөгдлийг нээгээгүй. Хаалт дотор арилжааны тоог харуулав.','',
        f'1. B стратегийн {b.eligible.sum():,} боломжийн {b.passed.sum()} нь 0.1R босгыг давж, {b.rejected.sum()} нь эрсдэлийн шүүлтээр хасагдаж, {b.executed.sum()} нь биелсэн.',
        '2. Дохио, татгалзалт, биелэлтийн тоо таарч байна. Давхардсан XRP байрлалын хориг сүүлийн дохиог хассан. Гурван арилжааг програмын алдаатай холбох баримт олдсонгүй.',
        '3. Таамгийн тархалт өөрчлөгдсөн. Үүнийг дангаар нь загварын чадвар буурсан баталгаа гэж үзэхгүй. prediction_drift.csv болон ev_ranking_validation.csv-г хамтад нь үзнэ.',
        f'4. Давтамжийн хувьд босго хатуу байна. 4–11 сарын {late.eligible.sum():,} боломжоос зардлын өмнө {late.no_cost_pass.sum():,}, дараа нь {late.passed.sum()} дохио давжээ. Босго бууруулснаар ашиг баталгаажихгүй.']
    for period in ['2025','last6','last12','last24']:
        z=rec[rec.period==period].set_index('name')
        a=z[z.index.str.match('^(p[0-9]|positive|floor|vol)')]
        lines.append(f'\n**{period}**\n')
        lines.append(f'5. Дасан зохицох {len(a)} хувилбараас {(a.total_return>z.loc["B","total_return"]).sum()} нь B-ээс өндөр өгөөжтэй. Медиан өгөөж {a.total_return.median():+.2%}. Дараалсан сонголтын дүн {show(z.loc[["rolling","expanding"]])}.')
        lines.append('6. Зардлын дараах өгөөж '+show(z.loc[list("ABCD")])+'.')
    freq=read('day_trading_suitability').set_index('name')
    stress=read('strategy_b_stress_test').set_index('name')
    over=read('overfitting_metrics')
    lines.extend(['','7. Өдөр тутмын хэрэглээнд баталгаажсан хувилбар алга. Нийт хугацааны өдөрт ногдох арилжаа '+', '.join(f'{k} {freq.loc[k,"per_day"]:.3f}' for k in 'ABCD')+'.',
        '8. B болон мэдрэмжийн хувилбаруудын бүтэн хугацааны өгөөж '+show(stress)+'.',
        f'9. Хоёр блокийн аль алинд засварласан p < 0.05 гарсан хувилбарын тоо {int((over.groupby("name").adjusted.max()<.05).sum())}. Олон удаагийн хайлт, хамааралтай туршилт, сүүлийн цөөн биелэлт нь дүгнэлтийг хязгаарлана.',
        '10. Стратегийг эцэслэхэд эрт байна. Эцсийн шалгалтын өгөгдөл хаалттай хэвээр үлдэнэ.'])
    atomic(r/'FINDINGS.md',lambda q:q.write_text('\n'.join(lines)+'\n',encoding='utf8'))

if __name__=='__main__':
    findings()
