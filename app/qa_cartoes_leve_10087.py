"""1.0087 r43: Cartões no esquema do Extrato no layout Leve, sem remover os controles existentes."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'runtime' / 'beta_static'


class CartoesLeve(unittest.TestCase):
    html = (STATIC / 'index.html').read_text('utf-8')
    js = (STATIC / 'beta.js').read_text('utf-8')
    css = (STATIC / 'beta.css').read_text('utf-8')

    def test_estrutura_leve_e_controles_preservados(self):
        cards = self.html[self.html.index('<section id="cards-view"'):self.html.index('</section>\n      </section>', self.html.index('<section id="cards-view"'))]
        for marker in ('class="leve-hello leve-cards-hello"', 'class="leve-summary leve-card-summary"', 'id="leve-card-cards"',
                       'id="card-select"', 'id="card-invoice-month"', 'id="invoice-options"', 'id="card-consultations"',
                       'id="new-card"', 'id="new-card-purchase"', 'id="import-card-purchases"', 'id="export-card-purchases"',
                       'id="invoice-metrics"', 'id="card-statement"'):
            self.assertIn(marker, cards)
        self.assertEqual(len(re.findall(r'data-leve-invoice="', cards)), 4)

    def test_cartoes_clicaveis_usam_o_seletor(self):
        self.assertIn('function renderLeveCardCards', self.js)
        self.assertIn("select.dispatchEvent(new Event('change', {bubbles:true}))", self.js)
        self.assertIn('renderLeveCardCards(activeCards);', self.js)
        self.assertIn("byId('leve-card-cards').replaceChildren();", self.js)

    def test_dias_agrupados_so_no_leve(self):
        self.assertIn("heading.className='leve-day-heading'", self.js)
        self.assertIn('#card-statement tr.leve-day-heading{display:none!important}', self.css)
        self.assertIn(':root[data-layout="leve"] #card-statement tr.leve-day-heading{display:table-row!important}', self.css)

    def test_ajuda(self):
        self.assertIn("('Layout Leve','No layout Leve, a página de Cartões segue o esquema do Extrato.",
                      (ROOT / 'runtime' / 'help_tutorials.py').read_text('utf-8'))


if __name__ == '__main__':
    unittest.main()
