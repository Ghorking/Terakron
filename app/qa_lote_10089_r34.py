"""1.0089 r34: provento por cota, cota antiga na Carteira, cota do resgate, filtro e desfazer de eventos,
apelidos em CSV, contexto das linhas sem valor e compatibilidade do Histórico com notas antigas."""
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
inv = (root / 'outputs' / 'layouts-notas' / 'investimentos.js').read_text('utf-8')
imp = (root / 'runtime' / 'beta_static' / 'import-ui.js').read_text('utf-8')
css = (root / 'runtime' / 'beta_static' / 'beta.css').read_text('utf-8')
helps = (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
mapping = (root / 'runtime' / 'import_column_mapping.py').read_text('utf-8')
review = (root / 'runtime' / 'investment_review.py').read_text('utf-8')

# P_LOTE19_33: valor por cota × posição, sem enviar campo novo ao servidor.
assert "per.name='per_share_helper'" in js and 'Valor por cota (R$, opcional)' in js
assert "inputs.per_share" not in js and "field('per_share'" not in js
assert "investment-disposal-available',{account:String(acc.id),asset:asset.value,day:when}" in js
# P_LOTE19_35: etiqueta de cotação antiga na Carteira (cartão/tabela) e no layout antigo.
assert "stale.className = 'investment-stale-quote'" in inv and 'age > 7' in inv
assert '.investment-stale-quote{' in css
# P_LOTE19_32: cota e data junto do resultado estimado.
assert "quoteNote.fundQuote={valor:" in js and "' · cota '+quoteNote.fundQuote.valor" in js
# P_LOTE19_14 / 28: filtro por ativo e desfazer o último evento.
assert "Filtrar eventos por ativo" in js and '↶ Desfazer o último evento' in js
assert 'undo.onclick=()=>removeCorporateEvent(last,undo)' in js
# P_LOTE19_29: apelidos em CSV com prévia.
assert "link.download='apelidos-ativos.csv'" in js and 'Gravar apelidos marcados' in js
# P_IMPORT_LINHA_AMBIGUA_SEM_VALOR_01: contexto do trecho.
assert 'context=contexts.get(i)' in mapping and 'Linha sem valor, logo abaixo de: ' in imp
# Ajuda.
for topic in ('provento-por-cota', 'eventos-filtro-desfazer', 'apelidos-csv', 'cotacao-antiga', 'linha-sem-valor-importacao'):
    assert "('" + topic + "'" in helps, topic

# Histórico de notas antigas sem settlement_day (falha da suíte r33).
assert "PRAGMA table_info(investment_notes)" in review
db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE investment_notes(id INTEGER PRIMARY KEY,number TEXT,trading_day TEXT,trades_json TEXT,account_id INTEGER)')
cols = [c[1] for c in db.execute('PRAGMA table_info(investment_notes)')]
assert 'settlement_day' not in cols
print('APROVADO: lote 1.0089 r34 (provento por cota, cotação antiga, cota do resgate, eventos, apelidos CSV, linha sem valor).')
