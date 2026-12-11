"""1.0087 r44: editar condições de um título de renda fixa (prévia sem gravar, confirmação com histórico)."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from qa_eventos_corporativos_10087 import base
import investment_records as records
from fixed_income_application import read_terms, fixed_asset
from finance_validation import FinanceValidationError


def cdb(db, rate='100'):
    terms = {'kind': 'cdb', 'expiry': '2028-01-10', 'issuer': 'Banco Fictício', 'cnpj': '', 'rate_type': 'cdi', 'rate': rate, 'code': ''}
    return fixed_asset(db, read_terms({'fixed_terms': terms, 'settlement_day': '2026-11-02'}), create=True)


def values(asset, **extra):
    v = dict(asset=str(asset), expiry='2028-01-10', issuer='Banco Fictício', cnpj='', rate_type='cdi', rate='110', code='', title='', confirm='0')
    v.update(extra)
    return v


class CondicoesTitulo(unittest.TestCase):
    def test_previa_nao_grava(self):
        db = base(); asset = cdb(db)
        result = records.save(db, 'title-terms-edit', values(asset))
        self.assertFalse(result['confirmed'])
        self.assertEqual(result['after']['terms']['rate'], '110')
        terms = json.loads(db.execute('SELECT terms FROM investment_fixed_titles WHERE asset=?', (asset,)).fetchone()[0])
        self.assertEqual(terms['rate'], '100')
        self.assertIn('100% do CDI', db.execute('SELECT name FROM investment_assets WHERE id=?', (asset,)).fetchone()[0])

    def test_confirmacao_grava_nome_e_historico(self):
        db = base(); asset = cdb(db)
        records.save(db, 'title-terms-edit', values(asset, confirm='1'))
        terms = json.loads(db.execute('SELECT terms FROM investment_fixed_titles WHERE asset=?', (asset,)).fetchone()[0])
        self.assertEqual(terms['rate'], '110')
        self.assertIn('110% do CDI', db.execute('SELECT name FROM investment_assets WHERE id=?', (asset,)).fetchone()[0])
        self.assertEqual(db.execute('SELECT COUNT(*) FROM investment_fixed_title_changes').fetchone()[0], 1)

    def test_sem_mudanca_e_conflito(self):
        db = base(); asset = cdb(db)
        with self.assertRaises(FinanceValidationError):
            records.save(db, 'title-terms-edit', values(asset, rate='100'))
        other = cdb(db, rate='110')
        with self.assertRaises(FinanceValidationError):
            records.save(db, 'title-terms-edit', values(asset, confirm='1'))
        self.assertNotEqual(asset, other)

    def test_validacao_da_taxa(self):
        db = base(); asset = cdb(db)
        with self.assertRaises(FinanceValidationError):
            records.save(db, 'title-terms-edit', values(asset, rate='0'))


class TelaECss(unittest.TestCase):
    def test_tela_do_ativo(self):
        js = (ROOT / 'outputs' / 'layouts-notas' / 'ativo.js').read_text('utf8')
        self.assertIn("'Editar condições do título'", js)
        self.assertIn("title-terms-edit", js)
        self.assertIn("rateInput.setAttribute('data-investment-decimal','')", js)
        self.assertIn('termsEdit.hidden=!item.fixed', js)

    def test_acoes_secundarias_leve(self):
        css = (ROOT / 'outputs' / 'layouts-notas' / 'paginas.css').read_text('utf8')
        self.assertIn(':root[data-layout="leve"] :is(#workspace,dialog) button:not(.primary)', css)
        for kept in (':not(.icon)', ':not([aria-pressed])', ':not([data-area])', ':not(.close-dialog)'):
            self.assertIn(kept, css)
        self.assertIn('button:focus-visible{outline', css)


if __name__ == '__main__':
    unittest.main()
