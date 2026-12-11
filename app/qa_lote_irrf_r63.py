from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).parent/'runtime'))
import note_conference as c
c.daily=lambda day:{}
c.resolve=lambda *args:{'ticker':'TEST3','isin':'','species':'ON','issuer':'TESTE'}
for actual in (False,True):
    n=dict(trading_day='2026-05-28',gross_cents=10000,printed_fees={'emolumentos':100},withholding_cents=20,
           printed_subtotals={'valor liquido das operacoes':10000},reported_net_cents=9900-(20 if actual else 0),
           trades=[dict(side='V',market='vista',security='TESTE ON',quantity=10,unit_price='10',gross_cents=10000)])
    c.review(n,dict(deduct=not actual,post_irrf=True,method='value'),'qa','workspace')
    assert n['review']['deduct'] is actual and n['review']['deduct_inferred']
    assert n['difference_cents']==0
    assert n['review']['post_irrf'] is (not actual)
    assert n['calculated_net_cents']==n['reported_net_cents']
print('APROVADO: líquido impresso determina IRRF nos dois sentidos; sem desconto duplicado.')
