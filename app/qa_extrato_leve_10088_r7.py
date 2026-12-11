"""1.0088 r7: Extrato no layout Leve (contas, período, resumo lateral, rolagem, saldos e versão)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'runtime' / 'beta_static'


class ExtratoLeveR7(unittest.TestCase):
    html = (STATIC / 'index.html').read_text('utf8')
    js = (STATIC / 'beta.js').read_text('utf8')
    css = (STATIC / 'beta.css').read_text('utf8')

    def test_contas_com_setas_lapis_e_mais(self):
        self.assertIn('data-leve-scroll="-1"', self.html)
        self.assertIn('data-leve-scroll="1"', self.html)
        self.assertIn("edit.className = 'icon leve-account-edit'", self.js)
        self.assertIn("edit.addEventListener('click', () => openAccount(account))", self.js)
        self.assertIn("add.addEventListener('click', () => openAccount())", self.js)

    def test_clicar_de_novo_desmarca(self):
        self.assertIn("filter.value = filter.value === button.dataset.accountId ? '' : button.dataset.accountId", self.js)

    def test_inativar_preservado(self):
        self.assertIn('id="account-archive-from-edit"', self.html)
        self.assertIn('openAccountArchive(account)', self.js)
        self.assertIn('data-menu-action="accounts"', self.html)
        # Os botões antigos continuam no DOM (só ocultos no Leve) para não quebrar os fluxos existentes.
        self.assertIn('id="leve-manage-accounts"', self.html)
        self.assertIn('id="leve-account-filters"', self.html)

    def test_periodo_e_resumo_lateral(self):
        self.assertIn('id="leve-period-slot"', self.html)
        self.assertIn('id="leve-overview-slot"', self.html)
        self.assertIn("'Resumo da conta · '+name:'Resumo geral'", self.js)
        self.assertIn('Limpar seleção · ver todas as contas', self.html)

    def test_rolagem_saldos_e_versao(self):
        self.assertIn('#entries thead th{position:sticky;top:0', self.css)
        self.assertIn('#leve-accounts-holder{position:sticky;top:var(--leve-header-h,0px)', self.css)
        self.assertIn('scrollbar-gutter:stable', self.css)
        self.assertIn("tableWrap?.addEventListener('wheel'", self.js)
        self.assertIn('.leve-summary [data-leve-total]{font-size:24px;font-weight:600}', self.css)
        self.assertIn('.leve-summary strong{font-size:18px;font-weight:600}', self.css)
        self.assertIn("label.className='app-version'", self.js)
        self.assertIn("found[2]?found[1]+' '+found[2]:found[1]", self.js)


if __name__ == '__main__':
    unittest.main()
