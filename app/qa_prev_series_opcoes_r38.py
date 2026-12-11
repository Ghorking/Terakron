"""1.0088 r38: opções Somente no Orçamento e nas Metas / Valor variável em séries já existentes."""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime'))
import recurrence_settings as rs  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE cards(account_id INTEGER);
CREATE TABLE recurrences(id INTEGER PRIMARY KEY, account_id INTEGER, description TEXT, kind TEXT, cents INTEGER,
  category_id INTEGER, frequency TEXT, interval INTEGER, count INTEGER, active INTEGER);
CREATE TABLE movements(id INTEGER PRIMARY KEY, recurrence_id INTEGER, occurrence_number INTEGER, day TEXT, cents INTEGER, deleted INTEGER DEFAULT 0);
INSERT INTO accounts VALUES (1,'Banco Fictício'),(2,'Conta do cartão');
INSERT INTO cards VALUES (2);
INSERT INTO recurrences VALUES
 (1,1,'Luz fictícia','expense',18000,5,'month',1,NULL,1),
 (2,1,'Salário fictício','income',800000,9,'month',1,NULL,1),
 (3,1,'Encerrada','expense',100,5,'month',1,NULL,0),
 (4,2,'Assinatura no cartão','expense',3990,5,'month',1,NULL,1);
INSERT INTO movements(recurrence_id,occurrence_number,day,cents) VALUES (1,1,'2026-10-20',-18000),(1,2,'2026-11-20',-22000);
''')
listed = {s['id']: s for s in rs.series(db)}
assert set(listed) == {1, 2}, listed  # encerradas e cartões ficam fora
assert listed[1]['show_in_statement'] and not listed[1]['variable_amount'] and listed[1]['average_cents'] is None
assert listed[1]['account'] == 'Banco Fictício' and listed[2]['kind'] == 'income'

assert rs.update(db, dict(recurrence_id=1, show_in_statement=True, variable_amount=True))['variable_amount']
assert rs.update(db, dict(recurrence_id=2, show_in_statement=False, variable_amount=False))['show_in_statement'] is False
listed = {s['id']: s for s in rs.series(db)}
assert listed[1]['variable_amount'] and listed[1]['average_cents'] == 20000
assert listed[2]['show_in_statement'] is False
rs.update(db, dict(recurrence_id=2, show_in_statement=True, variable_amount=False))
assert 2 not in rs.all_settings(db), 'voltar ao padrão remove a preferência'
for bad in (dict(recurrence_id=3, show_in_statement=True, variable_amount=False),
            dict(recurrence_id=4, show_in_statement=True, variable_amount=True),
            dict(recurrence_id=99, show_in_statement=True, variable_amount=False),
            dict(recurrence_id='1', show_in_statement=True, variable_amount=False),
            dict(recurrence_id=1, show_in_statement='sim', variable_amount=False)):
    try:
        rs.update(db, bad)
    except FinanceValidationError:
        pass
    else:
        raise AssertionError(bad)

runtime = ROOT / 'runtime'
account_http = (runtime / 'account_http.py').read_text(encoding='utf-8')
assert "/recurrence-series'" in account_http and "return '200 OK', {'series': found}" in account_http
access = (runtime / 'beta_access_http.py').read_text(encoding='utf-8')
assert 'recurrence-candidate-ignore|recurrence-settings)' in access
assert "if write and write[1] == 'recurrence-settings':\n                booleans += ('show_in_statement', 'variable_amount')" in access.replace('\r\n', '\n')
writes = (runtime / 'beta_writes.py').read_text(encoding='utf-8')
assert "'recurrence-settings': {'request_key','recurrence_id','show_in_statement','variable_amount'}" in writes
assert 'result = update_settings(db,data)' in writes
js = (runtime / 'beta_static' / 'beta.js').read_text(encoding='utf-8')
for marker in ("window.terakronSeriesOptions=", "'/recurrence-series'", "'/recurrence-settings'", "Opções das séries recorrentes",
               "series-options-link", "window.terakronSeriesOptions?.({categories, kind: row.kind})", "Mostrar todas as séries"):
    assert marker in js, marker
help_text = (runtime / 'help_tutorials.py').read_text(encoding='utf-8')
assert 'Opções das séries recorrentes' in help_text
print('ok - r38 opções das séries existentes')
