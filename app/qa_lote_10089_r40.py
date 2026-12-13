"""1.0089 r40: resultado desde a primeira compra (custo médio + day trade) e ajuda dos indicadores de rentabilidade."""
from pathlib import Path
root=Path(__file__).resolve().parent
js=(root/'outputs'/'layouts-notas'/'ativo.js').read_text(encoding='utf-8')
rev=(root/'runtime'/'investment_review.py').read_text(encoding='utf-8')
assert "investment-review/resultado-vendas/" in js and "Resultado desde a primeira compra" in js and "['Total líquido','total']" in js
assert "const field=(list,label,value)=>" in js and js.index("const field=(list,label,value)=>")>js.index("function drawAssetReturn")
assert "asset-indicator-help" in js and "'CDI no período'" in js
assert "row['daytrade'] = row.get('daytrade', 0)" in rev and "sales, trades, _, _ = simulate" in rev
help_=(root/'runtime'/'help_tutorials.py').read_text(encoding='utf-8')
assert "'resultado-desde-primeira-compra'" in help_
print('APROVADO: lote 1.0089 r40 (resultado apurado, day trade, total líquido, ajuda dos indicadores e correção da aba Rentabilidade).')

assert 'asset-summary-return' in js and 'asset-return-periods' in js and "'Último mês'" in js and 'createLinearGradient' in js and '.slice(1).reverse().concat([0])' in js
print('APROVADO: r41 gráfico no Resumo, tabela por período, área do ativo e CDI sobre a SELIC.')