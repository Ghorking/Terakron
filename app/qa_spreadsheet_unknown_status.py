"""Status spreadsheet desconhecido: parser e metadados, somente valores fictícios."""
import unittest
import base64,csv,io
from copy import deepcopy
from spreadsheet_import import SpreadsheetImport
from interchange_states import planning_metadata

class StatusTests(unittest.TestCase):
    def raw(self,status):
        return {'tipo':'Despesa','status':status,'data prevista':'20/01/2026',
                'data efetiva':'21/01/2026','valor previsto':'-199,70',
                'valor efetivo':'-205,80','descrição':'Compra fictícia QA',
                'conta':'Cartão QA','cartão':'Digital','id único':'qa-status-01'}

    def test_unknown_defaults_to_planned_without_realization(self):
        for status in ('Desconhecido','Pendente','0','',None,'   ',123):
            with self.subTest(status=status):
                raw=self.raw(status);original=deepcopy(raw);r=SpreadsheetImport.adapt(raw)
                self.assertNotIn('_sheet_error',r)
                self.assertEqual((r['estado'],r['registro']),('previsto','planejado'))
                self.assertEqual((r['data'],r['valor']),('20/01/2026','199.70'))
                self.assertEqual(planning_metadata(r)['state'],1)
                self.assertEqual(r['cartao'],'Digital')
                self.assertEqual(r['id_externo'],'externo:qa-status-01')
                self.assertTrue(any('assumido Previsto' in n for n in r['_sheet_notices']))
                self.assertEqual(raw,original)

    def test_known_states_preserved(self):
        for status,state,registry,value in (
            ('Previsto','previsto','planejado','199.70'),
            ('A definir','a_definir','planejado','199.70'),
            ('a_definir','a_definir','planejado','199.70'),
            (' CONFIRMADO ','confirmado','realizado','205.80'),
            ('Realizado','confirmado','realizado','205.80'),
            (' REALIZADO ','confirmado','realizado','205.80'),
            ('Conciliado','confirmado','realizado','205.80')):
            with self.subTest(status=status):
                r=SpreadsheetImport.adapt(self.raw(status))
                self.assertNotIn('_sheet_error',r)
                self.assertEqual((r['estado'],r['registro'],r['valor']),(state,registry,value))
                self.assertFalse(any('assumido Previsto' in n for n in r['_sheet_notices']))

    def test_other_errors_still_reported(self):
        raw=self.raw('Novo status');raw['valor previsto']='inválido'
        self.assertIn('_sheet_error',SpreadsheetImport.adapt(raw))

    def test_planned_still_requires_date(self):
        raw=self.raw('Novo status');raw['data prevista']=''
        r=SpreadsheetImport.adapt(raw)
        self.assertNotIn('_sheet_error',r)
        with self.assertRaises(ValueError):planning_metadata(r)

    def test_csv_and_xlsx_file_read(self):
        from file_imports import ImportFiles
        from openpyxl import Workbook
        raw=self.raw('Status novo')
        values=[raw.get(h.casefold(),'') for h in SpreadsheetImport.HEADERS]
        text=io.StringIO(newline='');writer=csv.writer(text,delimiter=';')
        writer.writerow(SpreadsheetImport.HEADERS);writer.writerow(values)
        book=Workbook();book.active.append(SpreadsheetImport.HEADERS);book.active.append(values)
        xlsx=io.BytesIO();book.save(xlsx)
        for name,content in [('fixture.csv',text.getvalue().encode('utf-8')),('fixture.xlsx',xlsx.getvalue())]:
            with self.subTest(name=name):
                original,rows=ImportFiles.read(name,base64.b64encode(content).decode())
                self.assertEqual(original,content)
                self.assertEqual(rows[0][0],2)
                item=rows[0][1]
                self.assertNotIn('_sheet_error',item)
                self.assertEqual((item['estado'],item['registro'],item['valor']),('previsto','planejado','199.70'))

    def test_realized_uses_effective_fields_without_reconciliation(self):
        from interchange_states import metadata
        r=SpreadsheetImport.adapt(self.raw('Realizado'))
        self.assertEqual((r['data'],r['valor']),('21/01/2026','205.80'))
        self.assertEqual(metadata(r,'2026-01-21'),dict(state=2,expected_day='2026-01-20',reconciled_day=None))
        raw=self.raw('Realizado');raw['valor efetivo']='inválido'
        self.assertIn('_sheet_error',SpreadsheetImport.adapt(raw))

    def test_missing_status_column_csv_and_xlsx(self):
        from file_imports import ImportFiles
        from openpyxl import Workbook
        headers=[h for h in SpreadsheetImport.HEADERS if h!='Status']
        values=[self.raw(None).get(h.casefold(),'') for h in headers]
        text=io.StringIO(newline='');writer=csv.writer(text,delimiter=';')
        writer.writerow(headers);writer.writerow(values)
        book=Workbook();book.active.append(headers);book.active.append(values)
        xlsx=io.BytesIO();book.save(xlsx)
        for filename,content in [('qa.csv',text.getvalue().encode()),('qa.xlsx',xlsx.getvalue())]:
            with self.subTest(filename=filename):
                _,rows=ImportFiles.read(filename,base64.b64encode(content).decode())
                self.assertEqual(rows[0][1]['estado'],'previsto')
                self.assertEqual(rows[0][1]['registro'],'planejado')

    def test_model_without_status_defaults_to_planned(self):
        r=SpreadsheetImport.adapt_model({'data':'20/01/2026','valor':'-199,70','descrição':'Fictício','conta':'Banco QA'})
        self.assertEqual((r['estado'],r['registro']),('previsto','planejado'))
        self.assertEqual(planning_metadata(r)['state'],1)

if __name__=='__main__':unittest.main(verbosity=2)
