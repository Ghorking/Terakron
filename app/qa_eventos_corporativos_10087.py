"""1.0087 r40: eventos que alteram quantidade e custo (desdobramento, grupamento, bonificação,
incorporação, subscrição e transferência de custódia). Dados fictícios em memória."""
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime'))
import investment_records as records
import investment_valuation as valuation
from finance_validation import FinanceValidationError

DAY = '2026-11-02'


def base():
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,active INTEGER,account_type TEXT)')
    db.executemany('INSERT INTO accounts VALUES(?,?,?,?)',
                   [(7, 'Corretora A', 1, 'brokerage'), (8, 'Corretora B', 1, 'brokerage')])
    records.ensure(db)
    for name, kind in (('AAAA3', 'Ação'), ('BBBB3', 'Ação'), ('AAAA1', 'Direito de subscrição'), ('FFFF11', 'FII')):
        records.save(db, 'asset-add', {'name': name, 'asset_class': kind})
    return db


def position(db, asset, quantity, price, account=7, day=DAY):
    records.save(db, 'position-add', {'account': str(account), 'asset': str(asset), 'day': day,
                                      'quantity': quantity, 'average_price': price})


def event(db, kind, asset, day='2026-11-10', account='', **extra):
    values = {'account': account, 'asset': str(asset), 'day': day, 'description': '', 'event_type': kind}
    values.update(extra)
    return records.save(db, 'event-add', values)


def holdings(db, day='2026-11-20', **filters):
    point, = valuation.valuation_points(db, [day], include_holdings=True, **filters)
    return {(h['account'], h['asset']): (h['quantity'], h['cost_cents']) for h in point['holdings']}


class Eventos(unittest.TestCase):
    def test_desdobramento_mantem_custo(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'split', 1, ratio_from='1', ratio_to='2')
        self.assertEqual(holdings(db)[7, 1], ('200', 100000))
        self.assertEqual(holdings(db, day='2026-11-09')[7, 1], ('100', 100000))

    def test_grupamento_em_todas_as_contas(self):
        db = base(); position(db, 1, '100', '10'); position(db, 1, '50', '12', account=8)
        event(db, 'reverse-split', 1, ratio_from='10', ratio_to='1')
        h = holdings(db)
        self.assertEqual(h[7, 1], ('10', 100000))
        self.assertEqual(h[8, 1], ('5', 60000))
        self.assertEqual(holdings(db, account_id=8), {(8, 1): ('5', 60000)})

    def test_fracoes_de_grupamento_e_bonificacao(self):
        db = base(); position(db, 1, '105', '10')
        event(db, 'reverse-split', 1, ratio_from='10', ratio_to='1')
        self.assertEqual(holdings(db)[7, 1], ('10', 100000))  # 10 de 10,5 ações; 0,5 vai a leilão
        db = base(); position(db, 1, '105', '10')
        event(db, 'bonus', 1, ratio_from='10', ratio_to='1')
        self.assertEqual(holdings(db)[7, 1], ('115', 105000))

    def test_bonificacao_soma_custo_atribuido(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'bonus', 1, ratio_from='10', ratio_to='1', unit_cost='5')
        self.assertEqual(holdings(db)[7, 1], ('110', 105000))

    def test_incorporacao_transfere_custo(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'merger', 1, ratio_from='2', ratio_to='1', target_asset='2')
        h = holdings(db)
        self.assertNotIn((7, 1), h)
        self.assertEqual(h[7, 2], ('50', 100000))
        self.assertEqual(holdings(db, asset_id=2), {(7, 2): ('50', 100000)})

    def test_transferencia_de_custodia_parcial(self):
        db = base(); position(db, 4, '100', '10')
        event(db, 'transfer', 4, account='7', target_account='8', quantity='40')
        h = holdings(db)
        self.assertEqual(h[7, 4], ('60', 60000))
        self.assertEqual(h[8, 4], ('40', 40000))
        self.assertEqual(holdings(db, account_id=8), {(8, 4): ('40', 40000)})

    def test_subscricao_exercida(self):
        db = base(); position(db, 1, '100', '10'); position(db, 3, '10', '0.5')
        event(db, 'subscription', 3, account='7', target_asset='1', quantity='10', unit_cost='20')
        h = holdings(db)
        self.assertNotIn((7, 3), h)
        self.assertEqual(h[7, 1], ('110', 100000 + 500 + 20000))

    def test_eventos_em_sequencia(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'split', 1, day='2026-11-05', ratio_from='1', ratio_to='2')
        event(db, 'transfer', 1, day='2026-11-06', account='7', target_account='8')
        event(db, 'reverse-split', 1, day='2026-11-07', ratio_from='4', ratio_to='1')
        h = holdings(db)
        self.assertNotIn((7, 1), h)
        self.assertEqual(h[8, 1], ('50', 100000))

    def test_custo_desconhecido_segue_desconhecido(self):
        db = base()
        records.save(db, 'position-add', {'account': '7', 'asset': '4', 'day': DAY, 'quantity': '10'})
        event(db, 'transfer', 4, account='7', target_account='8')
        self.assertEqual(holdings(db)[8, 4], ('10', None))

    def test_validacoes(self):
        db = base()
        with self.assertRaises(FinanceValidationError):
            event(db, 'split', 1, ratio_from='1', ratio_to='2')  # sem posição
        position(db, 1, '100', '10')
        with self.assertRaises(FinanceValidationError):
            event(db, 'split', 1, ratio_from='2', ratio_to='1')
        with self.assertRaises(FinanceValidationError):
            event(db, 'reverse-split', 1, ratio_from='1', ratio_to='2')
        with self.assertRaises(FinanceValidationError):
            event(db, 'transfer', 1, account='7', target_account='7')
        with self.assertRaises(FinanceValidationError):
            event(db, 'transfer', 1, account='7', target_account='8', quantity='101')
        with self.assertRaises(FinanceValidationError):
            event(db, 'merger', 1, ratio_from='1', ratio_to='1', target_asset='1')
        with self.assertRaises(FinanceValidationError):
            event(db, 'unknown', 1)

    def test_exclusao_e_anotacao(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'split', 1, ratio_from='1', ratio_to='3')
        snap = records.snapshot(db)
        corporate, = snap['corporate_events']
        self.assertIn('Desdobramento · 1:3', corporate['description'])
        records.save(db, 'corporate-event-remove', {'event': str(corporate['id'])})
        self.assertEqual(holdings(db)[7, 1], ('100', 100000))
        records.save(db, 'event-add', {'account': '7', 'asset': '1', 'day': '2026-11-10', 'description': 'Assembleia'})
        self.assertEqual(records.snapshot(db)['events'][0]['description'], 'Assembleia')
        records.save(db, 'event-add', {'account': '7', 'asset': '1', 'day': '2026-11-10', 'description': 'Outra',
                                       'event_type': 'note', 'ratio_from': '9'})
        self.assertEqual(holdings(db)[7, 1], ('100', 100000))

    def test_amortizacao_reduz_custo_e_migra_tabela_antiga(self):
        import investment_payouts as payouts
        db = base(); position(db, 4, '100', '10')
        db.execute('CREATE TABLE lifecycle_entries(id INTEGER PRIMARY KEY,deleted INTEGER)')
        db.execute('''CREATE TABLE investment_payouts(entry_id INTEGER PRIMARY KEY, asset INTEGER NOT NULL,
            cash_account INTEGER NOT NULL, payout_type TEXT NOT NULL CHECK(payout_type IN ('dividend','jcp','yield')),
            day TEXT NOT NULL, settlement_day TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0),
            receipt TEXT NOT NULL COLLATE NOCASE, UNIQUE(asset,cash_account,payout_type,settlement_day,cents,receipt))''')
        db.execute("INSERT INTO lifecycle_entries VALUES(1,0),(2,0)")
        db.execute("INSERT INTO investment_payouts VALUES(1,4,7,'yield','2026-11-05','2026-11-05',500,'')")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO investment_payouts VALUES(2,4,7,'amortization','2026-11-06','2026-11-06',20000,'')")
        payouts.ensure_kinds(db)
        payouts.ensure_kinds(db)
        db.execute("INSERT INTO investment_payouts VALUES(2,4,7,'amortization','2026-11-06','2026-11-06',20000,'')")
        self.assertEqual(db.execute('SELECT count(*) FROM investment_payouts').fetchone()[0], 2)
        self.assertEqual(holdings(db)[7, 4], ('100', 80000))
        self.assertEqual(holdings(db, day='2026-11-05')[7, 4], ('100', 100000))

    def test_venda_apos_desdobramento_usa_nova_quantidade(self):
        db = base(); position(db, 1, '100', '10')
        event(db, 'split', 1, ratio_from='1', ratio_to='2')
        from decimal import Decimal
        from investment_disposals import balances
        held, available = balances(db, 7, 1, '2026-11-20', '2026-11-20')
        self.assertEqual((held, available), (Decimal(200), Decimal(200)))


if __name__ == '__main__':
    result = unittest.main(exit=False, verbosity=1).result
    if result.wasSuccessful():
        print('APROVADO: eventos corporativos e de custódia alteram quantidade e custo.')
    sys.exit(0 if result.wasSuccessful() else 1)
