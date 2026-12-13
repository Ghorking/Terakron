"""1.0088 r18: títulos do Extrato sem corte e sem filtros, caixa de seleção visível e evolução na Visão geral."""
from pathlib import Path

root = Path(__file__).resolve().parent
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
assert "const minColumnWidth=i=>Math.max(i===invoiceActions?106:55,labelWidth(i),ledgerActionsWidth(i));" in js  # r21: + largura dos ícones
# r30: com todas as colunas medidas a largura é exata; senão continua minmax.
assert "'minmax('+min+'px,'+Math.max(min,sizes[i])+'px)'" in js and 'const allSized=' in js
assert "button.className='column-filter-button'" in js  # demais tabelas mantêm o filtro
css = (root / 'runtime' / 'beta_static' / 'beta.css').read_text('utf-8')
assert '#entries .column-filter-button,#entries .column-query{display:none!important}' in css
assert '#entries .bulk-selection-cell{position:sticky;right:0' in css
pages = (root / 'homologacao_paginas_notas.py').read_text('utf-8')
assert "main.append(cash,investmentEvolution(" in pages and "overview.append(main,distribution);" in pages
inv = (root / 'outputs' / 'layouts-notas' / 'investimentos.js').read_text('utf-8')
assert "point.cents ?? (partial ? point.covered_cents : null)" in inv and "'Posições com cotação'" in inv
assert '.investment-overview-main{' in (root / 'outputs' / 'layouts-notas' / 'paginas.css').read_text('utf-8')
assert 'Evolução na Visão geral' in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
print('APROVADO: colunas do Extrato e evolução da carteira na Visão geral.')
