"""Contrato de obrigatórios e opcionais: normalização sem banco real."""
import base64,csv,io,unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from file_imports import Imports,ImportFiles
from spreadsheet_import import SpreadsheetImport

class RequiredTests(unittest.TestCase):
    def setUp(self):
        self.importer=Imports(SimpleNamespace(parse_amount=lambda v:int(Decimal(v.replace(',','.'))*100)))
        self.catalog=dict(accounts=[dict(id=1,name='Banco QA',active=True,initial_day='2020-01-01'),dict(id=2,name='Reserva QA',active=True,initial_day='2020-01-01'),dict(id=3,name='Cartão QA',card_id=7,active=True,initial_day='2020-01-01')],
            cards=[dict(id=7,name='Cartão QA',active=True,account_id=3)],card_members=[dict(id=9,name='Digital',active=True,card_id=7)],
            categories=[dict(id=11,name='Alimentação',parent_id=None,kind='expense',unavailable=False)],contacts=[dict(id=12,name='Loja QA',archived=False)],methods=[dict(id=13,name='Pix',archived=False,kinds=['expense'])])
        self.raw=dict(data='20/01/2026',tipo='despesa',valor='19.70',conta='Banco QA')
    def normalize(self,raw):
        notes=[];op,external,cents=self.importer.normalize(raw,self.catalog,notices=notes);return op,notes
    def test_minimum_bank_and_default_status(self):
        op,notes=self.normalize(self.raw)
        self.assertTrue(op['planned']);self.assertEqual(op['lifecycle']['state'],1)
        self.assertEqual(op['amount'],'19.70');self.assertTrue(op['description'])
    def test_missing_required(self):
        for key in ('data','tipo','valor','conta'):
            raw=dict(self.raw);raw.pop(key)
            with self.subTest(key=key),self.assertRaises(ValueError):self.normalize(raw)
    def test_optional_unmatched_does_not_block(self):
        op,notes=self.normalize(dict(self.raw,categoria='Ausente',pessoa='Não cadastrado',meio='Sem cadastro'))
        self.assertIsNone(op['category_id']);self.assertIsNone(op['contact_id']);self.assertIsNone(op['payment_method_id'])
        self.assertEqual(sum('sem vínculo' in n for n in notes),3)
    def test_optional_matches_reused(self):
        op,_=self.normalize(dict(self.raw,categoria='Alimentação',pessoa='Loja QA',meio='Pix'))
        self.assertEqual((op['category_id'],op['contact_id'],op['payment_method_id']),(11,12,13))
    def test_transfer_requires_destination_only(self):
        with self.assertRaisesRegex(ValueError,'Conta de destino'):self.normalize(dict(self.raw,tipo='transferencia'))
        op,_=self.normalize(dict(self.raw,tipo='transferencia',conta_destino='Reserva QA'))
        self.assertEqual((op['source_id'],op['destination_id']),(1,2))
    def test_member_required_only_on_card(self):
        self.normalize(dict(self.raw,cartao='Texto opcional',_spreadsheet_export=True))
        with self.assertRaisesRegex(ValueError,'Cartão: informe'):self.normalize(dict(self.raw,conta='Cartão QA',_spreadsheet_export=True))
        preview=dict(allocations=[dict(number=1,display_number=1,due='2026-02-20',closing='2026-02-10',cents=1970)],signature='ficticia',exceeds_limit=False,limit_cents=100000,card_balance_cents=0,projected_balance_cents=-1970)
        adapter=SimpleNamespace(CardPurchases=lambda _:SimpleNamespace(preview=lambda _, *, card_snapshot=None:preview))
        with patch.dict('sys.modules',{'card_purchases':adapter}):
            op,_=self.normalize(dict(self.raw,conta='Cartão QA',cartao='Digital',_spreadsheet_export=True))
            self.assertEqual(op['member_id'],9);self.assertEqual(op['installments'],1)
    def test_identified_refund_requires_invoice_due(self):
        row=SpreadsheetImport.adapt({'tipo':'Despesa','status':'Realizado','data prevista':'20/01/2026',
                             'valor previsto':'-49,28','valor efetivo':'49,28','conta':'Cartão QA',
                             'cartão':'Digital','descrição':'Ajuste da operadora','id único':'terakron-estorno:7:1'})
        with self.assertRaisesRegex(ValueError,'Informe Venc. Fatura'):
            self.normalize(row)
        with patch('card_invoice_refunds.CardInvoiceRefunds.preview',return_value={'signature':'fixture'}):
            credit,_=self.normalize(dict(row,_sheet_refund_due='20/01/2026'))
        self.assertEqual((credit['kind'],credit['amount'],credit['invoice_due']),('invoice_refund','49.28','2026-01-20'))
        self.normalize(dict(row,conta='Banco QA'))

    def test_sheet_optional_columns_and_effective_values(self):
        stream=io.StringIO();writer=csv.writer(stream,delimiter=';');writer.writerow(['Tipo','Data prevista','Valor previsto','Conta']);writer.writerow(['Despesa','20/01/2026','-19,70','Banco QA'])
        _,rows=ImportFiles.read('qa.csv',base64.b64encode(stream.getvalue().encode()).decode())
        self.assertNotIn('_sheet_error',rows[0][1]);self.normalize(rows[0][1])
        row=SpreadsheetImport.adapt({'tipo':'Despesa','status':'Realizado','data prevista':'20/01/2026','valor previsto':'-19,70','conta':'Banco QA'})
        self.assertEqual((row['data'],row['valor'],row['registro']),('20/01/2026','19.70','realizado'))
        self.normalize(row)

if __name__=='__main__':unittest.main(verbosity=2)
