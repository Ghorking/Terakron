"""Directed regression against the isolated r23 opening-position edit."""
import sys
from decimal import Decimal
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path[:0] = [str(root/'runtime'),str(root)]
from qa_eventos_corporativos_10087 import base
from investment_records import save, snapshot
from finance_validation import FinanceValidationError

db = base()
account = db.execute('SELECT id FROM accounts WHERE active=1').fetchone()[0]
values = dict(account=str(account),day='2025-12-31',product='CRA',issuer='Exemplo',cnpj='',
              rate_type='ipca',rate='8.81',expiry='2029-07-16',code='CRA00000001',value='3754.98',applied='3122.50')
asset = save(db,'title-position-add',dict(values))['asset_id']


def position():
    return next(row for row in snapshot(db)['positions'] if row['asset']==asset)


original = position()
edit = dict(values,asset=str(asset),original_account=str(account),original_day=values['day'],
            expected=original['initial_value'],quantity='2',day='2026-01-02',code='CRA00000002',confirm='0')
assert not save(db,'title-position-edit',edit)['saved']
assert position() == original
assert save(db,'title-position-edit',dict(edit,confirm='1'))['saved']
row = position()
assert (row['day'],row['quantity']) == ('2026-01-02','2')
assert Decimal(row['initial_value']['value'])*2 == Decimal('3754.98')
assert Decimal(row['initial_value']['applied'])*2 == Decimal('3122.50')
assert 'CRA00000002' in db.execute('SELECT name FROM investment_assets WHERE id=?',(asset,)).fetchone()[0]
try:
    save(db,'title-position-edit',dict(edit,confirm='1'))
except FinanceValidationError:
    pass
else:
    raise AssertionError('edição antiga aceita')
assert position() == row
print('APROVADO: quantidade, totais, prévia sem gravação, alteração conjunta e proteção contra edição antiga.')

