"""1.0089 r29: marcadores de Ver meta, tabela do cartão, bloco Sugestão da prévia e estilos."""
from pathlib import Path
root = Path(__file__).resolve().parent / 'runtime' / 'beta_static'
goal = (root / 'goal-notices.js').read_text('utf-8')
beta = (root / 'beta.js').read_text('utf-8')
ui = (root / 'import-ui.js').read_text('utf-8')
css = (root / 'beta.css').read_text('utf-8')
assert 'P_META_VER_DETALHE_01' in goal and 'goal-row-focus' in goal and 'focusGoal(notice)' in goal, 'Ver meta sem foco na categoria'
assert 'cardMinWidths' in beta and "'fr)'" in beta, 'colunas da fatura sem largura proporcional'
assert 'import-rule-actions' in ui and 'block.prepend(value,heading)' in ui, 'bloco Sugestão sem ordem fixa'
for marker in ('#card-statement.columns-adjusted{width:100%', '#card-statement>thead{position:sticky', 'goal-row-focus',
               '#import-preview tr.import-rule-row .import-rule-aligned', '.asset-return-legend .asset-return-toggle'):
    assert marker in css, marker
print('APROVADO: r29 (Ver meta, tabela do cartão, Sugestão da prévia, legenda e indicadores).')