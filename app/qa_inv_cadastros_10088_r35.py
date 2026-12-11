"""1.0088 r35: Investimentos > Cadastros mostra Contas e Ativos e cotações na área principal, sem perder acessos."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
menu = (root / 'outputs' / 'layouts-notas' / 'investimentos.js').read_text('utf-8')
css = (root / 'runtime' / 'beta_static' / 'beta.css').read_text('utf-8')

# Menu único: Cadastros continua com as quatro consultas e Cadastros e consultas segue abrindo o pop-up completo.
# r41: Cadastros passa a Contas, Ativos, Cotações e Automações; Cadastros e consultas sai do menu (cada operação tem lugar próprio).
assert "['Cadastros',['Contas','Ativos','Cotações','Automações']]" in menu
# Contas e Ativos e cotações deixam de abrir o pop-up direto e passam a ser consultas na área principal.
assert "if(text==='Ativos e cotações'){await manage('quote-add');return}" not in js
assert "if(text==='Contas'){await manage('portfolio-link');return}" not in js
assert "const catalogTabs=new Set(['Contas','Ativos','Cotações']);" in js
assert 'filters.hidden=catalogTabs.has(activeTab);' in js and 'if(filters.hidden){renderCatalog();return}' in js
# Cada ação preserva o modo do pop-up compartilhado, já preenchido com a conta ou o ativo.
for mode, key in (('account-new', None), ('account-edit', 'account'), ('portfolio-link', 'account'), ('account-archive', 'account'),
                  ('asset-add', None), ('asset-edit', 'asset'), ('quote-add', 'asset'), ('asset-archive', 'asset')):
    call = f"catalogManage('{mode}'" + (f",{{{key}:a.id}})" if key else ')')
    assert call in js, call
# A lista é atualizada ao fechar o pop-up (inclusive depois do formulário de conta).
assert "byId('invest-dialog').addEventListener('close'" in js and "accountDialog.addEventListener('close',reloadCatalog,{once:true})" in js
# Nomes acessíveis nas ações por ícone, busca rotulada e datas em DD/MM/AAAA.
assert "node.title=label;node.setAttribute('aria-label',label)" in js
assert "search.setAttribute('aria-label','Buscar ativo por nome ou código')" in js
assert "'Cotação '+noteDay(q.day)" in js
assert '.investment-catalog-head' in css and '@media (max-width:640px){.investment-catalog-head input[type=search]' in css
# Ajuda da operação.
sys.path.insert(0, str(root / 'runtime'))
import help_tutorials  # noqa: E402
text = (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
assert "('cadastros-investimentos','Organizar Investimentos: ＋ Novo, Movimentações e Cadastros'" in text
print('APROVADO: r35 — Contas e Ativos e cotações como consulta em Investimentos → Cadastros, com todas as ações preservadas.')
