from datetime import date
from decimal import Decimal
import json
import sqlite3
from unittest.mock import patch

from finance_validation import FinanceValidationError
from investment_application_assets import read_asset_terms
from investment_other_valuation import estimate_other, factor

def terms(kind, **extra):
    return read_asset_terms(dict(day='2026-12-01', invested_amount='100',
        asset_terms=dict(kind=kind, name='Fictício', identifier='QA123', quantity='2', **extra)))

for kind in ('pgbl','vgbl','coe'):
    fields={'issuer_cnpj':'12.345.678/0001-95'}
    if kind=='coe': fields['expiry']='2028-12-01'
    assert terms(kind,fees='1,25',**fields)['fees_cents']==125
assert terms('other')['key']==('other','qa123')
assert terms('other',fees='1,25',correction='manual')['fees_cents']==125
foreign=dict(exchange='NYSE',currency='USD',unit_price='10',exchange_rate='5')
assert terms('foreign_stock',**foreign)['key']==('foreign_stock','NYSE','QA123','USD')
for kind,invalid in [('other',dict(fees='-1')),('other',dict(correction='auto')),('other',dict(expiry='2020-01-01')),
                     ('coe',dict(issuer_cnpj='00000000000000',expiry='2028-01-01')),
                     ('foreign_stock',dict(foreign,unit_price='9'))]:
    try: terms(kind,**invalid)
    except FinanceValidationError: pass
    else: raise AssertionError((kind,invalid))
day=date.fromisoformat
first,last=day('2026-12-01'),day('2026-12-03')
daily={first:Decimal('0.10'),day('2026-12-02'):Decimal('0.20')}
for index in ('CDI','Selic'):
    contract=terms('other',correction='auto',index=index,index_percent='110',annual_rate='0')
    assert factor(contract,first,last,daily,{})==Decimal('1.0011')*Decimal('1.0022')
contract=terms('other',correction='auto',index='Prefixado',annual_rate='12')
assert factor(contract,first,last,{},{}).quantize(Decimal('0.000001'))==Decimal('1.000900')
contract=terms('other',correction='auto',index='IPCA',index_percent='50',annual_rate='0')
assert factor(contract,day('2026-10-01'),day('2026-11-01'),{},{day('2026-10-01'):Decimal('1')})==Decimal('1.005')
with sqlite3.connect(':memory:') as db:
    db.executescript("""
        CREATE TABLE investment_fund_applications(account,asset,day,settlement_day,invested_cents);
        CREATE TABLE investment_positions(account,asset,day,quantity);
        CREATE TABLE investment_receipt_terms(account,asset,day,terms);
        CREATE TABLE investment_fund_debits(account,asset,day,entry_id);
        CREATE TABLE lifecycle_entries(id,account_id,kind,cents,state,deleted,realized_day);
        INSERT INTO investment_fund_applications VALUES(1,2,'2026-12-01','2026-12-01',10050);
        INSERT INTO investment_positions VALUES(1,2,'2026-12-01','2');
        INSERT INTO investment_fund_debits VALUES(1,2,'2026-12-01',3);
        INSERT INTO lifecycle_entries VALUES(3,1,'expense',10050,2,0,'2026-12-01');
    """)
    receipt=terms('other',correction='auto',index='CDI',index_percent='100',annual_rate='0',fees='0.50')
    db.execute("INSERT INTO investment_receipt_terms VALUES(1,2,'2026-12-01',?)",(json.dumps(receipt),))
    with patch('investment_other_valuation.series',return_value=daily):
        assert estimate_other(db,1,2,'2026-12-03',Decimal(2),10050)[0]==10030
        assert estimate_other(db,1,2,'2026-12-03',Decimal(1),5025)[0]==5015
        assert estimate_other(db,1,2,'2026-12-03',Decimal(1),900) is None
    with patch('investment_other_valuation.series',return_value={}):
        assert estimate_other(db,1,2,'2026-12-03',Decimal(2),10050) is None
print('APROVADO: condições por recibo, câmbio, custos e fatores de CDI, Selic, IPCA e prefixado.')
