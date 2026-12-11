"""Normalização/calendário sem banco; não comprova gravação SQLCipher."""
import unittest
from decimal import Decimal
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from file_imports import Imports
from card_calendar import BillingRules
from card_terms import CardTerms

class InvoiceTests(unittest.TestCase):
    def test_import_automatically_calculates_and_accepts_line_correction(self):
        catalog=dict(accounts=[dict(id=1,name='Cartão QA',active=True,initial_day='2026-01-01',card_id=7)],
                     cards=[dict(id=7,name='Cartão QA',active=True,account_id=1)],categories=[],contacts=[],methods=[])
        accounts=SimpleNamespace(parse_amount=lambda value:int(Decimal(value.replace(',','.'))*100))
        importer=Imports(accounts)
        rules=BillingRules(10,20,'next')
        def preview(payload, *, card_snapshot=None):
            cycle=rules.cycle_for(date.fromisoformat(payload['purchased']))
            rows=CardTerms.invoice([dict(number=1,cents=19970,closing=cycle.closing.isoformat(),due=cycle.due.isoformat())],payload,rules)
            rows[0]['display_number']=payload['first_installment']
            return dict(allocations=rows,signature='ficticia',exceeds_limit=False,limit_cents=100000,
                        card_balance_cents=0,projected_balance_cents=-19970)
        raw=dict(data='2026-01-20',tipo='despesa',valor='199.70',conta='Cartão QA',descricao='Fictício',
                 registro='planejado',estado='previsto',data_prevista='2026-01-20')
        with patch.dict('sys.modules',{'card_purchases':SimpleNamespace(CardPurchases=lambda accounts:SimpleNamespace(preview=preview))}):
            notes=[];op,_,_=importer.normalize(raw,catalog,notices=notes)
            self.assertTrue(op['planned'])
            self.assertEqual(op['invoice_month'],'')
            self.assertTrue(any('2026-02-20' in n for n in notes))
            notes=[];op,_,_=importer.normalize(dict(raw,mes_fatura='2026-03'),catalog,notices=notes)
            self.assertEqual(op['invoice_month'],'2026-03')
            self.assertTrue(any('2026-03-20' in n for n in notes))
            with self.assertRaisesRegex(ValueError,'anterior à fatura da data da compra'):
                importer.normalize(dict(raw,mes_fatura='2026-01'),catalog)

    def test_calendar_boundaries_preserved(self):
        self.assertEqual(BillingRules(10,20,'current').cycle_for(date(2026,1,10)).due,date(2026,1,20))
        self.assertEqual(BillingRules(10,20,'next').cycle_for(date(2026,1,10)).due,date(2026,2,20))
        self.assertEqual(BillingRules(31,5,'next').cycle_for(date(2026,2,28)).due,date(2026,4,5))

if __name__=='__main__':unittest.main(verbosity=2)
