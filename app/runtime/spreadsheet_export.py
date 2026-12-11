"""Excel e CSV com cabeçalhos aceitos pelo importador de planilhas."""
import csv
import io
from datetime import date
from decimal import Decimal

from spreadsheet_import import SpreadsheetImport
from statement_export import StatementExport, write_excel


class SpreadsheetExport:
    DATES = ('Data prevista','Data efetiva','Venc. Fatura','Data competência')
    AMOUNTS = ('Valor previsto','Valor efetivo')

    @classmethod
    def document(cls, stem, items, *, spreadsheet):
        columns = SpreadsheetImport.HEADERS
        rows = []
        for item in items:
            values = []
            for name in columns:
                value = item.get(name,'')
                if name in cls.DATES and value:
                    day = date.fromisoformat(value)
                    value = day if spreadsheet else day.strftime('%d/%m/%Y')
                elif name in cls.AMOUNTS and value != '':
                    value = Decimal(value)/100 if spreadsheet else StatementExport.decimal(value)
                elif not spreadsheet:
                    value = StatementExport.safe(value)
                values.append(value)
            rows.append(values)
        if spreadsheet:
            content = write_excel(columns, rows, date_columns=(3,4,5,21),
                                  amount_column=(6,7), widths=tuple(max(16,len(h)+3) for h in columns))
            return dict(filename=stem+'.xlsx',content=content,
                        mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        stream = io.StringIO(newline='')
        writer = csv.writer(stream,delimiter=';',lineterminator='\r\n')
        writer.writerow(columns)
        writer.writerows(rows)
        return dict(filename=stem+'.csv',content=stream.getvalue().encode('utf-8-sig'),mime='text/csv; charset=utf-8')

    @classmethod
    def statement(cls, month, rows, categories, accounts, contacts, methods, *, spreadsheet):
        items = []
        related_transfers = set()
        for row in rows:
            if row.get('projected_invoice') or row.get('card_payment_id'):
                continue
            category = categories.get(row.get('category_id'))
            parent = categories.get(category['parent_id']) if category else None
            state = row['state']
            realized = state in ('Confirmado','Conciliado')
            transfer = row['is_transfer']
            amount, account, counterpart = row['cents'],row['account'],''
            if transfer:
                if realized:
                    transfer_key = ('transfer',row.get('transfer_id') or row.get('entry_id') or row['id'],row['day'])
                elif row.get('entry_id'):
                    transfer_key = ('planned',row['entry_id'],row['day'])
                else:
                    transfer_key = ('series',row['id'],row.get('occurrence_number'),row['day'])
                if transfer_key in related_transfers:
                    continue
                related_transfers.add(transfer_key)
                source, target = row.get('source_id'), row.get('destination_id')
                if not source or not target:
                    continue
                account, counterpart, amount = accounts[source],accounts[target],-abs(amount)
            items.append({
                'Tipo':'Transferência' if transfer else 'Receita' if amount>0 else 'Despesa',
                'Status':'Conciliado' if state=='Conciliado' else 'Realizado' if realized else
                         'Confirmado · previsto' if state=='Confirmado · previsto' else 'Previsto',
                'Data prevista':row.get('expected_day') or row['day'],'Data efetiva':row['day'] if realized else '',
                'Valor previsto':amount,'Valor efetivo':amount if realized else '',
                'Descrição':row['description'],'Conta':account,'Conta transferência':counterpart,
                'Categoria':(parent or category or {}).get('name',''),
                'Subcategoria':category['name'] if parent else '',
                'Contato':contacts.get(row.get('contact_id'),''),'Forma':methods.get(row.get('payment_method_id'),''),
                'ID Único':f"terakron-extrato:{row['entry_id']}" if row.get('entry_id') else '',
            })
        return cls.document(f'extrato_{month}',items,spreadsheet=spreadsheet)
