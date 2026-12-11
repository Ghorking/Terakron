"""1.0088 r21: sugestões do histórico ao digitar a descrição do Novo lançamento e retirada de Salvar como modelo."""
import sqlite3
import sys
from datetime import date
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from entry_suggestions import history  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''CREATE TABLE movements(id INTEGER PRIMARY KEY,account_id INT,description TEXT,cents INT,day TEXT,category_id INT,
    contact_id INT,payment_method_id INT,transfer_id INT,deleted INT DEFAULT 0);
    CREATE TABLE cards(id INTEGER PRIMARY KEY,account_id INT);
    CREATE TABLE reversals(id INTEGER PRIMARY KEY,movement_id INT,original_movement_id INT);
    INSERT INTO cards(account_id) VALUES(9);''')
rows = [
    (1, 'Mercado Fictício', -3540, '2026-11-20', 1, None, 1, None, 0),
    (1, 'Mercado Ficticio', -4110, '2026-12-01', 1, 7, None, None, 0),
    (1, 'Mercado fictício', -9999, '2026-12-02', 1, None, 1, None, 1),       # excluído
    (2, 'Supermercado QA', -1000, '2025-01-01', 1, None, None, None, 0),     # palavra no meio, antigo
    (1, 'Mercearia rara', -500, '2026-12-05', None, None, None, None, 0),
    (1, 'Mercado transferência', -100, '2026-12-05', None, None, None, 5, 0),  # transferência
    (9, 'Mercado no cartão', -100, '2026-12-05', None, None, None, None, 0),   # conta de cartão
    (1, 'Salário QA', 120000, '2026-12-05', None, None, 2, None, 0),
]
db.executemany('INSERT INTO movements(account_id,description,cents,day,category_id,contact_id,payment_method_id,transfer_id,deleted) '
               'VALUES(?,?,?,?,?,?,?,?,?)', rows)
db.execute('INSERT INTO movements(account_id,description,cents,day) VALUES(1,"Mercado estornado",-50,"2026-12-06")')
db.execute('INSERT INTO reversals(movement_id) VALUES((SELECT max(id) FROM movements))')
today = date(2026, 12, 8)
assert history(db, 'm', today) == [] and history(db, '  ', today) == []
found = history(db, 'merc', today)
names = [g['description'] for g in found]
assert names[0] == 'Mercado Ficticio', names                 # agrupa sem acento/maiúsculas, o mais recente nomeia
first = found[0]
assert first['count'] == 2 and first['amount_cents'] == 4110 and first['last_day'] == '2026-12-01'
assert first['category_id'] == 1 and first['contact_id'] == 7 and first['payment_method_id'] == 1  # completa com o anterior
assert first['kind'] == 'expense' and first['account_id'] == 1
assert 'Mercearia rara' in names and 'Supermercado QA' not in names  # 'merc' só casa início de palavra
for excluded in ('Mercado transferência', 'Mercado no cartão', 'Mercado estornado'):
    assert excluded not in names, excluded
assert [g['description'] for g in history(db, 'super', today)] == ['Supermercado QA']
assert [g['description'] for g in history(db, 'fict merc', today)] == ['Mercado Ficticio']
assert history(db, 'sal', today)[0]['kind'] == 'income'

runtime = (root / 'runtime' / 'beta_runtime.py').read_text('utf-8')
assert "result['history']=history(db,query)" in runtime
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert 'function attachLedgerSuggestions(form)' in js
assert "if(scope==='ledger'){if(search)attachLedgerSuggestions(form);return;}" in js
assert "Mantido o que você informou: " in js and "Sugestões para a descrição" in js
assert "attachEntryTemplates(byId('entry-form'),'ledger');attachEntryTemplates(byId('purchase-form'),'card');" in js
assert 'Sugerir categoria com IA' in (root / 'runtime' / 'beta_static' / 'index.html').read_text('utf-8') or 'Sugerir categoria com IA' in js
assert "const minColumnWidth=i=>Math.max(i===invoiceActions?106:55,labelWidth(i),ledgerActionsWidth(i));" in js  # lixeira do IR visível
assert "if(actions>80)return 'minmax('+actions+'px,1fr)';" in js
assert 'id="entry-delete" class="entry-delete-action" hidden>Excluir lançamento</button>' in (root / 'runtime' / 'beta_static' / 'index.html').read_text('utf-8')
assert "entryDeleteSource=button.closest('tr');" in js and "byId('entry-dialog').close();\n  target.click();" in js
assert 'ou abra Editar lançamento e use Excluir lançamento' in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
assert '.entry-autocomplete{' in (root / 'runtime' / 'beta_static' / 'beta.css').read_text('utf-8')
assert "('modelos','Preencher o lançamento com sugestões'" in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
print('APROVADO: sugestões do histórico (frequência e recência, modelos primeiro) no Novo lançamento, sem Salvar como modelo na conta.')
