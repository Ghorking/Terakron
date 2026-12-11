"""1.0088 r17: falha da IA local na ajuda da nota gera mensagem clara, não "Resposta da IA inválida"."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from ia_campos_candidata import suggest

pages = ['NOTA DE NEGOCIACAO 148325620 05/11/2026\nC VISTA LFTB11 F11 10 100,00 1.000,00 D\nLiquido para 07/11/2026 1.000,00 D']
for failure in ([], None, 'texto'):
    try:
        suggest(pages, lambda prompt, schema, failure=failure: failure)
    except ValueError as error:
        assert 'não respondeu a tempo ou está indisponível' in str(error), error
    else:
        raise AssertionError('falha da IA aceita')
jobs = (root / 'runtime' / 'ia_perguntas_jobs.py').read_text('utf-8')
assert 'num_ctx=16384,num_predict=600,timeout=300' in jobs
repair = (root / 'runtime' / 'note_ai_repair.py').read_text('utf-8')
assert 'def model_reply(prompt, schema, *, num_ctx=4096, num_predict=150, timeout=110):' in repair
assert 'timeout=timeout' in repair

# Ajuste da diferença na corretagem (nota importada com divergência).
import json, sqlite3
from investment_notes import adjust_divergence, divergences, record_divergence
from finance_validation import FinanceValidationError

db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE investment_notes(id INTEGER PRIMARY KEY, fees_cents INTEGER, trades_json TEXT)')
trades = [dict(side='C', gross_cents=30000, fee_cents=10, b3_cents=6, other_cents=4),
          dict(side='C', gross_cents=10000, fee_cents=5, b3_cents=3, other_cents=2)]
db.execute('INSERT INTO investment_notes VALUES(1,15,?)', (json.dumps(trades),))
# calculado -40015; impresso -40019: corretagem precisa subir 4 centavos.
record_divergence(db, 1, dict(reported_net_cents=-40019, difference_cents=-4), 'qa')
result = adjust_divergence(db, 1, 'qa')
assert result == dict(id=1, fees_cents=19, adjusted_cents=4), result
fees, stored = db.execute('SELECT fees_cents,trades_json FROM investment_notes WHERE id=1').fetchone()
saved = json.loads(stored)
assert fees == 19 and [t['fee_cents'] for t in saved] == [13, 6] and [t['other_cents'] for t in saved] == [7, 3]
assert -sum(t['gross_cents'] for t in saved) - fees == -40019
assert divergences(db) == {}
try:
    adjust_divergence(db, 1, 'qa')
except FinanceValidationError as error:
    assert 'não tem diferença' in str(error)
else:
    raise AssertionError('ajuste repetido aceito')
# Diferença maior que a corretagem é recusada sem alterar nada.
record_divergence(db, 1, dict(reported_net_cents=0, difference_cents=500), 'qa')
try:
    adjust_divergence(db, 1, 'qa')
except FinanceValidationError as error:
    assert 'negativa' in str(error)
else:
    raise AssertionError('corretagem negativa aceita')
assert db.execute('SELECT fees_cents FROM investment_notes WHERE id=1').fetchone()[0] == 19
records = (root / 'runtime' / 'investment_records.py').read_text('utf-8')
assert "'note-divergence-adjust': {'note'}" in records
assert '|note-divergence-adjust|' in (root / 'runtime' / 'beta_access_http.py').read_text('utf-8')
assert 'Ajustar diferença na corretagem' in (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert 'Importada com divergência' in (root / 'homologacao_paginas_notas.py').read_text('utf-8')
print('APROVADO: falha da IA local explicada; limites maiores na seleção de campos; ajuste da diferença na corretagem.')
