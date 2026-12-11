"""1.0088 r22: posição inicial com busca, ativo novo no formulário e posição por valor para títulos privados."""
import re
from pathlib import Path

root = Path(__file__).resolve().parent
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
for marker in ("function enhancePositionAdd(box,classes)", "select.add(new Option('+ Cadastrar ativo novo','__new'))",
               "positionExtra=mode==='position-add'?enhancePositionAdd(box,classes):null;",
               "await api(path+'asset-add',body)", "await api(path+'position-add',position)",
               "await api(path+'quote-add',{asset,day:v.day,price:byValue.value,source:'Posição informada pelo usuário'",
               "nameInput.value===autoName"):
    assert marker in js, marker
kinds = re.search(r"positionByValueKinds=new Set\(\[(.*?)\]\)", js)[1]
for kind in ('CDB', 'CRA', 'CRI', 'LCA', 'LCI', 'Debênture'):
    assert repr(kind) in kinds or "'" + kind + "'" in kinds, kind
assert "'position-add':['Registrar posição inicial',['account','asset','day','quantity','average_price']]" in js
records = (root / 'runtime' / 'investment_records.py').read_text('utf-8')
assert "'position-add': {'account','asset','day','quantity'}" in records and "'quote-add': {'asset','day','price','source'}" in records
assert "return {'saved':True, 'asset_id':asset_id} if action=='asset-add'" in records
assert "'title-position-add': {'account','day','product','issuer','cnpj','rate_type','rate','expiry','code','value','applied'}" in records
assert 'def title_position(db, v):' in records
assert "await api(path+'title-position-add'" in js and "codeInput.placeholder='CRA0220073P'" in js
assert '|position-add|position-edit|title-position-add|quote-add|' in (root / 'runtime' / 'beta_access_http.py').read_text('utf-8')

import sqlite3, sys  # noqa: E402
sys.path.insert(0, str(root / 'runtime'))
import investment_records as ir  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402
db = sqlite3.connect(':memory:')
db.executescript("CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,active INT,account_type TEXT);"
                 "INSERT INTO accounts VALUES(1,'Corretora',1,'brokerage');")
v = dict(account='1', day='2025-12-31', product='CRA', issuer='Securitizadora Ficticia', cnpj='', rate_type='ipca', rate='8,81',
         expiry='2029-07-16', code='cra0220073p', value='3754.98', applied='3122.50')
asset = ir.save(db, 'title-position-add', dict(v))['asset_id']
name, kind = db.execute('SELECT name,kind FROM investment_assets WHERE id=?', (asset,)).fetchone()
assert kind == 'CRA' and name.endswith('CRA0220073P'), name
assert db.execute('SELECT quantity FROM investment_positions WHERE asset=?', (asset,)).fetchone() == ('1',)
assert db.execute('SELECT average_price FROM investment_position_costs WHERE asset=?', (asset,)).fetchone() == ('3122.50',)
assert db.execute('SELECT price FROM investment_quotes WHERE asset=?', (asset,)).fetchone() == ('3754.98',)
for bad, text in ((dict(v, product='Ação'), 'classe'), (dict(v, rate_type='x'), 'indexador'),
                  (dict(v, value='0'), 'valor da posição'), (dict(v, day='2026-01-01', expiry='2025-01-01'), 'vencimento')):
    try:
        ir.save(db, 'title-position-add', bad)
    except FinanceValidationError as error:
        assert text in str(error).lower(), error
    else:
        raise AssertionError(text)
help_text = (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
assert "('posicao-inicial','Informar a posição de um ativo que você já tinha'" in help_text
print('APROVADO: posição inicial com busca, ativo novo e valor para títulos privados.')