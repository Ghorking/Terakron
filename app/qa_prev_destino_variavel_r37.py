"""1.0088 r37: série só no Orçamento/Metas, valor variável pela média das 3 últimas e auto preenchimento."""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime'))
import recurrence_settings as rs  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE recurrences(id INTEGER PRIMARY KEY, active INTEGER DEFAULT 1);
CREATE TABLE movements(id INTEGER PRIMARY KEY, recurrence_id INTEGER, occurrence_number INTEGER, day TEXT, cents INTEGER, deleted INTEGER DEFAULT 0);
CREATE TABLE cards(account_id INTEGER);
INSERT INTO recurrences(id) VALUES (1),(2),(3);
''')

# Sem tabela de preferências: nada muda.
rows = [dict(id=1, cents=10000, realized=None)]
assert rs.apply(db, rows) == rows and 'show_in_statement' not in rows[0]

# Padrão (Extrato, valor fixo) não grava linha.
rs.save(db, 1, True, False)
assert rs.all_settings(db) == {}
rs.save(db, 1, False, False)
rs.save(db, 2, True, True)
assert rs.all_settings(db) == {1: dict(statement=False, variable=False), 2: dict(statement=True, variable=True)}
for bad in (('sim', False), (True, 1)):
    try:
        rs.save(db, 3, *bad)
    except FinanceValidationError:
        pass
    else:
        raise AssertionError('preferência inválida aceita')

# Média das 3 últimas realizadas, ignorando excluídas.
db.executemany('INSERT INTO movements(recurrence_id,occurrence_number,day,cents,deleted) VALUES (?,?,?,?,?)', [
    (2, 1, '2026-08-20', -18000, 0), (2, 2, '2026-09-20', -21000, 0), (2, 3, '2026-10-20', -19500, 0),
    (2, 4, '2026-11-20', -99999, 1), (2, 5, '2026-11-21', -20400, 0)])
assert rs.averages(db, {2}) == {2: dict(cents=round((21000 + 19500 + 20400) / 3), samples=3)}
rows = [dict(id=1, cents=5000, realized=None), dict(id=2, cents=20000, realized=None),
        dict(id=2, cents=20000, realized=dict(movement_id=9)), dict(id=3, cents=700, realized=None)]
rs.apply(db, rows)
assert rows[0]['show_in_statement'] is False and rows[0]['cents'] == 5000
assert rows[1]['variable_amount'] and rows[1]['cents'] == 20300 and rows[1]['series_cents'] == 20000 and rows[1]['average_samples'] == 3
assert rows[2]['cents'] == 20000 and 'series_cents' not in rows[2], 'ocorrência realizada mantém o valor'
assert 'show_in_statement' not in rows[3]


class FakeRecurrences:
    def scheduled(self, month, pending_only=False):
        assert pending_only and month == '2026-12'
        return [dict(account_id=1, category_id=10, kind='expense', cents=5000),
                dict(account_id=1, category_id=11, kind='expense', cents=2000),
                dict(account_id=1, category_id=11, kind='expense', cents=1000),
                dict(account_id=1, category_id=None, kind='expense', cents=999),
                dict(account_id=50, category_id=10, kind='expense', cents=77777),
                dict(account_id=1, category_id=20, kind='income', cents=300000)]


db.execute('INSERT INTO cards VALUES (50)')
report = dict(rows=[
    dict(category_id=9, kind='expense', children=[dict(category_id=10, kind='expense', children=[]),
                                                    dict(category_id=11, kind='expense', children=[])]),
    dict(category_id=20, kind='income', children=[]),
    dict(category_id=30, kind='expense', children=[])])
rs.budget_scheduled(db, FakeRecurrences(), report, '2026-12')
root, income, empty = report['rows']
assert root['scheduled'] == 8000 and root['children'][0]['scheduled'] == 5000 and root['children'][1]['scheduled'] == 3000
assert income['scheduled'] == 300000 and 'scheduled' not in empty

# Integração estática.
runtime = (ROOT / 'runtime' / 'beta_runtime.py').read_text(encoding='utf-8')
assert "item.get('show_in_statement') is False" in runtime and 'budget_scheduled(db, accounts.recurrences, report, month)' in runtime
writes = (ROOT / 'runtime' / 'beta_writes.py').read_text(encoding='utf-8')
assert "{'first_paid','show_in_statement','variable_amount'}" in writes and 'save_settings(db, result' in writes
assert "k not in ('show_in_statement', 'variable_amount')" in writes
assert 'apply_settings(db,rows)' in (ROOT / 'runtime' / 'recurrences.py').read_text(encoding='utf-8')
html = (ROOT / 'runtime' / 'beta_static' / 'index.html').read_text(encoding='utf-8')
assert 'name="series_budget_only"' in html and 'name="series_variable"' in html and 'Somente no Orçamento e nas Metas' in html
js = (ROOT / 'runtime' / 'beta_static' / 'beta.js').read_text(encoding='utf-8')
for marker in ("data.show_in_statement = !budgetOnly", "if (seriesBox) seriesBox.hidden = !seriesOptions", "' · média das ' + (item.average_samples || 3) + ' últimas'",
               "'Recorrências previstas: '", "fields.series_variable.checked=Boolean(c.variable)",
               # auto preenchimento ao digitar, com preferência para desligar
               "Preencher pelo histórico ao digitar", "autofillOn()", "restoreAuto()", "description.setSelectionRange(typed.length",
               "deleting=String(event.inputType||'').startsWith('delete')", "event.key==='Tab'&&!event.shiftKey"):
    assert marker in js, marker
access = (ROOT / 'runtime' / 'beta_access_http.py').read_text(encoding='utf-8')
assert "booleans += ('first_paid', 'show_in_statement', 'variable_amount')" in access
assert "{'first_paid','show_in_statement','variable_amount'} if write and write[1] == 'recurring'" in access
print('ok - r37 destino, valor variável e auto preenchimento')
