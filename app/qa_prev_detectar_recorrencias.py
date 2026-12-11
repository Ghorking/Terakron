"""P_PREV_DETECTAR_RECORRENCIAS_01: detecção de recorrências no histórico fictício, somente leitura."""
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
from recurrence_detection import detect, normalize  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE movements(id INTEGER PRIMARY KEY, account_id INTEGER, description TEXT, day TEXT, cents INTEGER,
  category_id INTEGER, deleted INTEGER DEFAULT 0, transfer_id INTEGER, recurrence_id INTEGER);
CREATE TABLE recurrences(id INTEGER PRIMARY KEY, account_id INTEGER, description TEXT, kind TEXT, active INTEGER);
CREATE TABLE reversals(id INTEGER PRIMARY KEY, movement_id INTEGER, original_movement_id INTEGER);
''')


def add(account, description, day, cents, **extra):
    fields = dict(account_id=account, description=description, day=day.isoformat(), cents=cents, **extra)
    db.execute(f'INSERT INTO movements({",".join(fields)}) VALUES({",".join("?" * len(fields))})', tuple(fields.values()))


def month(year, number, day):
    return date(year, number, day)


today = date(2026, 12, 8)
for n in range(1, 12):  # aluguel fixo, dia 5
    add(1, f'ALUGUEL APTO {n:02d}/11', month(2026, n, 5), -250000, category_id=7)
for n, cents in zip(range(7, 12), (-18990, -21340, -17650, -20410, -19800)):  # luz variável
    add(1, 'Energia Elétrica Fictícia', month(2026, n, 20), cents)
for n in range(1, 12):  # salário
    add(1, 'SALARIO EMPRESA FICTICIA', month(2026, n, 30 if n != 2 else 27), 800000)
for k in range(8):  # semanal
    add(1, 'Feira do bairro', date(2026, 10, 3) + timedelta(days=7 * k), -9000)
for y in (2024, 2025, 2026):  # anual
    add(1, 'IPVA FICTICIO', date(y, 1, 15), -150000)
for day in (date(2026, 3, 2), date(2026, 5, 19), date(2026, 6, 1), date(2026, 9, 27)):  # irregular
    add(1, 'Restaurante Exemplo', day, -12000)
for n in range(8, 12):  # transferência, excluído e gerado por recorrência ficam fora
    add(1, 'Transferência poupança', month(2026, n, 10), -50000, transfer_id=n)
    add(1, 'Assinatura apagada', month(2026, n, 11), -3990, deleted=1)
    add(1, 'Academia programada', month(2026, n, 12), -9900, recurrence_id=1)
for n in range(6, 12):  # já tem recorrência ativa equivalente
    add(1, 'Internet Fibra', month(2026, n, 15), -11990)
db.execute("INSERT INTO recurrences VALUES(1, 1, 'INTERNET FIBRA', 'expense', 1)")
for n in range(8, 12):  # estornos não contam
    add(2, 'Estorno teste', month(2026, n, 3), 5000)
db.executemany('INSERT INTO reversals(movement_id) SELECT id FROM movements WHERE description=?', [('Estorno teste',)])
before = db.total_changes

result = {c['key']: c for c in detect(db, today)}
assert db.total_changes == before, 'A detecção não pode gravar'
assert set(result) == {'aluguel apto', 'energia eletrica ficticia', 'salario empresa ficticia', 'feira do bairro', 'ipva ficticio'}, set(result)
rent = result['aluguel apto']
assert (rent['frequency'], rent['interval'], rent['day_of_month'], rent['cents'], rent['variable']) == ('month', 1, 5, 250000, False)
assert rent['kind'] == 'expense' and rent['category_id'] == 7 and rent['next_day'] == '2026-12-05' and rent['occurrences'] == 11
light = result['energia eletrica ficticia']
assert light['variable'] and light['cents'] == round((17650 + 20410 + 19800) / 3) and light['value_source'].startswith('média')
assert result['salario empresa ficticia']['kind'] == 'income' and result['salario empresa ficticia']['frequency'] == 'month'
assert result['feira do bairro']['frequency'] == 'week' and result['feira do bairro']['next_day'] == '2026-11-28'
assert result['ipva ficticio']['frequency'] == 'year' and result['ipva ficticio']['next_day'] == '2027-01-15'
assert detect(db, today, account_id=2) == []
assert normalize('NETFLIX.COM 12/03 PARC 3/12') == 'netflix com'
# P_PREV_CONFIRMAR_CANDIDATOS_01: Ignorar fica guardado e o candidato não volta; dados inválidos são recusados.
from recurrence_detection import display_name, ignore  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402
db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT)')
db.execute("INSERT INTO accounts VALUES(1,'Conta fictícia')")
for bad in (dict(account='1', kind='expense', key='Aluguel Apto'), dict(account='x', kind='expense', key='aluguel apto'),
            dict(account='1', kind='outro', key='aluguel apto'), dict(account='9', kind='expense', key='aluguel apto')):
    try:
        ignore(db, bad)
    except FinanceValidationError:
        pass
    else:
        raise AssertionError(bad)
assert ignore(db, dict(account='1', kind='expense', key='aluguel apto')) == {'saved': True}
assert ignore(db, dict(account='1', kind='expense', key='aluguel apto')) == {'saved': True}
assert 'aluguel apto' not in {c['key'] for c in detect(db, today)} and 'feira do bairro' in {c['key'] for c in detect(db, today)}
assert display_name('Conta de luz QA 11/2026') == 'Conta de luz QA' and display_name('Netflix parc 3/12') == 'Netflix'
ui = (Path(__file__).resolve().parent / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert "api('/api/workspaces/'+current+'/recurrence-candidates')" in ui and "recurrence-candidate-ignore'" in ui
assert "set('status','planned')" in ui and "fields.repeat.checked=true" in ui and "openEntry();" in ui
assert "value.classList.toggle('negative',c.kind==='expense')" in ui
http = (Path(__file__).resolve().parent / 'runtime' / 'beta_access_http.py').read_text('utf-8')
assert '|recurrence-candidate-ignore' in http
print('APROVADO: detecção de recorrências — mensal fixa e variável, semanal, anual e receita; exclusões preservadas; nada gravado na detecção; Ignorar guardado; aviso, Criar e Ignorar no Extrato.')
