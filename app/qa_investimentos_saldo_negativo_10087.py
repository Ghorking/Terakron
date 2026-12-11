"""1.0087 r38: venda sem saldo inicial não vira posição negativa no total; extensões das notas no runtime."""
import sqlite3
import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime'))
import investment_valuation as valuation


def base():
    db = sqlite3.connect(':memory:')
    db.executescript("""
    CREATE TABLE investment_positions(account,asset,day,quantity);
    CREATE TABLE investment_quotes(asset,day,price,source);
    CREATE TABLE investment_assets(id INTEGER PRIMARY KEY,name,kind,active);
    INSERT INTO investment_assets VALUES(1,'AAAA3','Ação',1),(2,'BBBB11','FII',1),(3,'Contrato','Opção',1);
    INSERT INTO investment_quotes VALUES(1,'2026-11-30','10.00','QA'),(2,'2026-11-30','100.00','QA'),(3,'2026-11-30','1.00','QA');
    """)
    return db


def change(day, asset, quantity, kind, name, bought=0, sold=0, paid=0):
    return (day, 7, asset, Decimal(quantity), kind, name, Decimal(bought), Decimal(sold), Decimal(paid))


class SaldoNegativo(unittest.TestCase):
    def point(self, changes):
        point, = valuation.valuation_points(base(), ['2026-11-30'], include_sides=True, include_holdings=True,
                                            changes=changes, market_quotes=False)
        return point

    def test_venda_sem_saldo_fica_fora_do_total(self):
        point = self.point([
            change('2026-11-03', 1, 10, 'Ação', 'AAAA3', bought=10, paid=10000),      # compra 10 x 10,00
            change('2026-11-04', 2, -5, 'FII', 'BBBB11', sold=5),                     # venda sem saldo inicial
        ])
        self.assertEqual(point['covered_cents'], 10000)
        self.assertEqual(point['positive_cents'], 10000)
        self.assertEqual(point['negative_cents'], 0)
        self.assertIsNone(point['cents'], 'Total completo não pode ser informado com histórico incompleto.')
        self.assertIn(2, point['missing'])
        self.assertIn('Quantidade negativa', point['missing'][2])
        fii, = [h for h in point['holdings'] if h['asset'] == 2]
        self.assertIsNone(fii['cents'])
        self.assertIsNone(fii['cost_cents'])
        self.assertEqual(fii['quantity'], '-5')

    def test_posicao_positiva_continua_igual(self):
        point = self.point([change('2026-11-03', 1, 10, 'Ação', 'AAAA3', bought=10, paid=10000)])
        self.assertEqual(point['cents'], 10000)
        self.assertEqual(point['missing'], {})

    def test_venda_maior_que_compra_zera_valor_e_avisa(self):
        point = self.point([
            change('2026-11-03', 1, 10, 'Ação', 'AAAA3', bought=10, paid=10000),
            change('2026-11-05', 1, -15, 'Ação', 'AAAA3', sold=15),
        ])
        self.assertEqual(point['covered_cents'], 0)
        self.assertIn(1, point['missing'])

    def test_derivativo_continua_sem_avaliacao_por_unidade(self):
        point = self.point([change('2026-11-03', 3, -100, 'Opção', 'Contrato', sold=100)])
        self.assertEqual(point['missing'][3], 'Multiplicador do contrato indisponível')


class ExtensoesNotas(unittest.TestCase):
    def test_sem_carregamento_solto(self):
        parts = ROOT / 'outputs' / 'layouts-notas'
        self.assertEqual(sorted(p.name for p in parts.glob('*.py')), [])
        for path in (ROOT / 'runtime').glob('notas_*.py'):
            text = path.read_text('utf-8')
            self.assertNotIn('spec_from_file_location', text, path.name)
            self.assertNotIn('layouts-notas', text.replace('outputs/layouts-notas. A ordem', ''), path.name)
        self.assertNotIn('spec_from_file_location', (ROOT / 'homologacao_layout_notas.py').read_text('utf-8'))

    def test_instala_uma_vez_na_ordem(self):
        import notas_extensoes
        import investment_notes
        import note_conference
        import beta_imports
        # C02: os remendos foram incorporados aos módulos; a instalação continua idempotente e sem etapas.
        self.assertTrue(notas_extensoes.install_all() or notas_extensoes._installed)
        self.assertFalse(notas_extensoes.install_all())
        self.assertEqual(notas_extensoes.ORDER, ())
        self.assertEqual(investment_notes._prepare_xp_note_pages.__module__, 'investment_notes')
        self.assertEqual(investment_notes.prepare_note_pages.__module__, 'investment_notes')
        self.assertTrue(hasattr(note_conference, '_review_bmf') and hasattr(note_conference, '_resolve_base'))
        self.assertTrue(hasattr(beta_imports.BetaImports, '_note_commit_base'))
        import inspect
        self.assertEqual(valuation.monthly_balance_sheet.__module__, 'investment_valuation')
        self.assertIn('market_quotes=True', inspect.getsource(valuation.monthly_balance_sheet))
        import notas_btg_integracao
        self.assertTrue(hasattr(notas_btg_integracao, 'header'))
        self.assertTrue(hasattr(notas_btg_integracao, 'btg'))
        self.assertFalse(hasattr(notas_btg_integracao, 'install'))


if __name__ == '__main__':
    result = unittest.main(exit=False, verbosity=1).result
    if result.wasSuccessful():
        print('APROVADO: posições negativas fora do total e extensões das notas instaladas do runtime.')
    sys.exit(0 if result.wasSuccessful() else 1)
