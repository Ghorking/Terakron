"""1.0088 r16: nota com divergência é importada; vale o líquido impresso e a diferença fica registrada."""
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
notes = (root / 'runtime' / 'investment_notes.py').read_text('utf-8')
assert "raise FinanceValidationError('O líquido diverge." not in notes
assert 'record_divergence(db,new_id,note,actor)' in notes and "result['divergence'] = divergence" in notes
cash = (root / 'runtime' / 'sinacor_cash_trades.py').read_text('utf-8')
assert 'A nota usa preço médio arredondado, mas o líquido impresso' not in cash
actions = (root / 'runtime' / 'investment_note_actions.py').read_text('utf-8')
assert "'investment_note_divergences'):" in actions
pages = (root / 'homologacao_paginas_notas.py').read_text('utf-8')
assert 'noteConfirm.disabled=Boolean(v.pending.length||v.deduct===null||v.post_irrf===null);' in pages
assert 'Vale o que está escrito na nota' in pages and 'noteConfirm.disabled=false;' in pages
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert "Diferença registrada (impresso − calculado)" in js and 'registrada: valeu o líquido impresso' in js
assert 'Quando o líquido diverge' in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')

from investment_notes import record_divergence, divergences

db = sqlite3.connect(':memory:')
assert divergences(db) == {}
record_divergence(db, 7, dict(reported_net_cents=-100_000, difference_cents=3), 'qa')
assert divergences(db, {7}) == {7: dict(difference_cents=3, calculated_net_cents=-100_003, reported_net_cents=-100_000)}
assert divergences(db, {8}) == {}
print('APROVADO: divergência não bloqueia, líquido impresso prevalece e diferença registrada.')
