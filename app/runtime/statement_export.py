"""Read-only CSV for reconciliation, distinct from the one-operation import layout."""
import csv
import io
from datetime import date
from statement_filters import filter_statement


def write_excel(columns, rows, *, date_columns, amount_column, widths):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    try:
        sheet = book.active
        sheet.title = 'Lancamentos'
        sheet.append(columns)
        for index, row in enumerate(rows, 2):
            sheet.append(row)
            for cell in sheet[index]:
                if isinstance(cell.value, str):
                    cell.data_type = 's'
            for column in date_columns:
                sheet.cell(index, column).number_format = 'dd/mm/yyyy'
            for column in (amount_column,) if isinstance(amount_column,int) else amount_column:
                sheet.cell(index, column).number_format = '#,##0.00;[Red]-#,##0.00'
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='17664E')
            cell.alignment = Alignment(vertical='center')
        sheet.row_dimensions[1].height = 24
        sheet.freeze_panes = 'A2'
        sheet.auto_filter.ref = sheet.dimensions
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        stream = io.BytesIO()
        book.save(stream)
        return stream.getvalue()
    finally:
        book.close()


class StatementExport:
    COLUMNS=('tipo','data','conta','descricao','categoria','subcategoria','pessoa','meio','valor','saldo_posterior','id_lancamento','id_transferencia','id_serie','ocorrencia','total_ocorrencias','situacao','id_estorno','estorno_de')

    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def safe(value):
        text=str(value or '')
        return "'"+text if text.lstrip().startswith(('=','+','-','@')) or text.startswith(('\t','\r','\n')) else text

    @staticmethod
    def decimal(cents):
        if cents is None:return ''
        return ('-' if cents<0 else '')+str(abs(cents)//100)+','+str(abs(cents)%100).zfill(2)

    @classmethod
    def monthly(cls, month, rows, categories, *, spreadsheet=False):
        """Monthly web statement for consultation, including dated forecasts."""
        columns = ('data','conta','descricao','categoria','subcategoria','tipo','situacao','valor',
                   'id_lancamento','id_serie','ocorrencia')
        lines = []
        text = str if spreadsheet else cls.safe
        for row in rows:
            category = categories.get(row.get('category_id'))
            parent = categories.get(category['parent_id']) if category else None
            root = parent or category
            series = row.get('occurrence') or {}
            kind = 'transferencia' if row['is_transfer'] else 'receita' if row['cents'] > 0 else 'despesa'
            day = date.fromisoformat(row['day'])
            lines.append([
                day if spreadsheet else day.strftime('%d/%m/%Y'), text(row['account']), text(row['description']),
                text(root['name'] if root else ''), text(category['name'] if parent else ''),
                kind, row['state'], row['cents'] / 100 if spreadsheet else cls.decimal(row['cents']),
                '' if row.get('projected_invoice') or (series and row['state'] in ('Previsto','Confirmado · previsto')) else row['id'],
                f"{series['kind']}:{series['id']}" if series else '', series.get('number', ''),
            ])
        if spreadsheet:
            payload = write_excel(columns, lines, date_columns=(1,), amount_column=8,
                                  widths=(14,24,42,24,24,18,16,15,17,22,14))
            return {'filename':f'extrato_{month}.xlsx', 'content':payload,
                    'mime':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, delimiter=';', lineterminator='\r\n')
        writer.writerow(columns)
        writer.writerows(lines)
        return {'filename':f'extrato_{month}.csv', 'content':stream.getvalue().encode('utf-8-sig'),
                'mime':'text/csv; charset=utf-8'}

    def report(self,query):
        value=query.get('account_id',[''])[0]
        with self.accounts.write_lock,self.accounts.mutation():
            if value and (not value.isdecimal() or not any(str(a['id'])==value for a in self.accounts.list())):raise ValueError('Conta não encontrada.')
            categories=self.accounts.categories()
            data=filter_statement(self.accounts.statement(int(value) if value else None),categories,query.get('start',[None])[0],query.get('end',[None])[0],query.get('category',[None])[0])
            if len(data['rows'])>10000:raise ValueError('Selecione um período menor para exportar até 10.000 linhas.')
            category_map={c['id']:c for c in categories};people={c['id']:c['name'] for c in self.accounts.contacts.list()};methods={m['id']:m['name'] for m in self.accounts.payment_methods.list()}
            stream=io.StringIO(newline='');writer=csv.writer(stream,delimiter=';',lineterminator='\r\n');writer.writerow(self.COLUMNS)
            for row in data['rows']:
                category=category_map.get(row.get('economic_category_id',row.get('category_id')));root=category_map.get(category['parent_id']) if category and category['parent_id'] else category
                kind='saldo_inicial' if row['opening'] else 'transferencia' if row.get('transfer_id') else 'receita' if row['cents']>0 else 'despesa'
                texts=[kind,row['day'],row['account'],row['description'],root['name'] if root else '',category['name'] if category and category['parent_id'] else '',people.get(row.get('contact_id'),''),methods.get(row.get('payment_method_id'),'')]
                number=row.get('transfer_occurrence_number') or row.get('occurrence_number');total=row.get('transfer_recurrence_count') or row.get('recurrence_count');series=row.get('transfer_recurrence_id') or row.get('recurrence_id')
                writer.writerow([self.safe(t) for t in texts]+[self.decimal(row['cents']),self.decimal(row.get('balance')),'' if row['opening'] else row['id'],row.get('transfer_id') or '',('transferencia:' if row.get('transfer_recurrence_id') else 'lancamento:')+str(series) if series else '',number or '',total or '','saldo_inicial' if row['opening'] else 'confirmado',row.get('reversal_id') or '',row.get('reversal_of') or ''])
        start=data['start'] or 'inicio';end=data['end'] or 'fim'
        return dict(filename=f'extrato_{start}_{end}.csv',content='\ufeff'+stream.getvalue(),rows=len(data['rows']))
