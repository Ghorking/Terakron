"""1.0088 r20: Editar nota em pop-up no formato da importação (liquidação, IRRF na conta e rateio)."""
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from investment_note_edit import note_number, reallocated, groups  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402

for bad in ('', 'x1', '0', None, 7):
    try:
        note_number(bad)
    except FinanceValidationError:
        pass
    else:
        raise AssertionError(bad)
assert note_number('12') == 12
trades = [dict(side='V', security='A', instrument={'ticker': 'AAAA3'}, gross_cents=30000, b3_cents=6, other_cents=5, fee_cents=11),
          dict(side='V', security='A', instrument={'ticker': 'AAAA3'}, gross_cents=10000, b3_cents=2, other_cents=1, fee_cents=3),
          dict(side='C', security='B', instrument={'ticker': 'BBBB11'}, gross_cents=60000, b3_cents=12, other_cents=4, fee_cents=16)]
assert groups(trades) == [[0, 1], [2]]
by_order = reallocated(trades, 10, 'orders')
by_value = reallocated(trades, 10, 'value')
assert sum(t['other_cents'] for t in by_order) == 10 == sum(t['other_cents'] for t in by_value)
assert by_order[2]['other_cents'] == 5 and by_value[2]['other_cents'] == 6
assert all(t['fee_cents'] == t['b3_cents'] + t['other_cents'] for t in by_value)
assert trades[2]['other_cents'] == 4  # original preservado

writes = (root / 'runtime' / 'beta_writes.py').read_text('utf-8')
assert "'investment-note-edit': {'note','revision','settlement_day','post_irrf','method','values','items','request_key'}" in writes  # r22: + values/items
assert "from investment_note_edit import apply as edit_note" in writes
http = (root / 'runtime' / 'beta_access_http.py').read_text('utf-8')
assert '|investment-note-edit(?:-preview)?|' in http and "booleans += ('post_irrf',)" in http
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert "window.terakronOpenNoteEdit(lock.note,()=>refresh())" in js
assert "noteEdit.onclick=()=>window.terakronOpenNoteEdit(id" in js
assert '|investment-note-edit|' in js
assert 'id="note-edit-open"' in (root / 'runtime' / 'beta_static' / 'index.html').read_text('utf-8')
pages = (root / 'homologacao_paginas_notas.py').read_text('utf-8')
assert "(PARTS/'editar-nota.js')" in pages and "(PARTS/'editar-nota.css')" in pages
edit = (root / 'outputs' / 'layouts-notas' / 'editar-nota.js').read_text('utf-8')
assert 'Criar lançamento do IRRF na conta?' in edit and 'window.terakronOpenNoteEdit=openNoteEdit' in edit
assert "('Editar nota'," in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
print('APROVADO: Editar nota em pop-up (liquidação, IRRF na conta e rateio), aberto pelo Extrato e pelo detalhe da nota.')
