"""1.0088 r41: estrutura de Investimentos — Novo ativo com posição inicial, Cadastros em abas e ＋ Novo; as 15 operações seguem acessíveis."""
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
js = (root / 'runtime' / 'beta_static' / 'beta.js').read_text('utf-8')
menu = (root / 'outputs' / 'layouts-notas' / 'investimentos.js').read_text('utf-8')
pages = (root / 'homologacao_paginas_notas.py').read_text('utf-8')
css = (root / 'runtime' / 'beta_static' / 'beta.css').read_text('utf-8')

# Menu: ＋ Novo, Movimentações com Eventos e Cadastros em quatro abas, sem o pop-up genérico.
assert "['Cadastros',['Contas','Ativos','Cotações','Automações']]" in menu
assert "'Operação em conta','Eventos','Documentos']]" in menu and "['Eventos',()=>manage('event-add')]" in menu
assert "'Cadastros e consultas'" not in menu
for mode in ('fund-new', 'investment-exit', 'payout-new'):
    assert f"','{mode}']" in menu, mode
assert 'setupInvestmentMenu(side,workspaceLayout,hub,content,manage);' in pages
assert '.investment-quick-add' in css and '.investment-initial-position' in css

# Todas as 15 operações continuam com um acesso fora do seletor genérico.
access = {
    'account-new': "catalogManage('account-new')", 'account-edit': "catalogManage('account-edit'",
    'account-archive': "catalogManage('account-archive'", 'portfolio-link': "catalogManage('portfolio-link'",
    'asset-add': "catalogManage('asset-add')", 'asset-edit': "catalogManage('asset-edit'",
    'asset-archive': "catalogManage('asset-archive'", 'position-add': "catalogManage('position-add',{asset:a.id})",
    'positions-import': "catalogManage('positions-import')", 'quote-add': "catalogManage('quote-add')",
    'event-add': "catalogManage('event-add',{asset:a.id})", 'cash': "await manage('cash')",
}
for mode, needle in access.items():
    assert needle in js, (mode, needle)
assert "if(text==='Extrato da conta'){await manage('cash');return}" in js

# Pop-up focado: sem o seletor Operação quando aberto por uma ação, e restaurado no acesso genérico.
assert "choice.closest('label').hidden=true;byId('invest-title').textContent=choice.selectedOptions[0]?.text||'Investimentos';" in js
assert "choice.closest('label').hidden=false;byId('invest-title').textContent='Investimentos';" in js

# Novo ativo grava o ativo e a posição inicial (quantidade 0 por padrão).
assert "if(mode==='asset-add')addInitialPosition(box,accounts.filter(eligible));" in js
assert "quantity.value='0'" in js and "if(options.length===1)account.value=String(options[0].id);" in js
assert "await api(path+'position-add',body)" in js and "quantity:position.quantity||'0'" in js
assert "Ativo cadastrado, mas a posição inicial não foi registrada" in js

# Posições por data e cotações manuais continuam consultáveis.
assert "'Posições por data ('+(records.positions||[]).length+')'" in js and "activeTab==='Cotações'" in js

sys.path.insert(0, str(root / 'runtime'))
import help_tutorials  # noqa: E402,F401
text = (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
assert 'Novo ativo com posição inicial' in text and 'A quantidade vem com 0' in text
print('APROVADO: r41 — Novo ativo com posição inicial, Cadastros em abas, ＋ Novo e Eventos; as 15 operações seguem acessíveis.')
assert "const editAsset=action('✎ Editar ativo',()=>openTermsEditor(catalogue[selected]));" in (root / 'outputs' / 'layouts-notas' / 'ativo.js').read_text('utf-8')
print('APROVADO: r43 — Editar ativo abre o editor completo conforme o tipo de ativo.')
