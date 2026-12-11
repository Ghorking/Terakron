"""Extrato realizado em uma operação por linha, no padrão de importação."""
import base64
import csv
import io
from datetime import date
from file_imports import ImportFiles
from statement_export import StatementExport, write_excel
from statement_filters import filter_statement
from planning_search import PlanningSearch
from movement_search import MovementSearch


class InterchangeExport:
    def __init__(self,accounts):self.accounts=accounts

    def reversal_notice(self,rows):
        exported={':'.join(row[10].split(':')[-2:]) for row in rows}
        with self.accounts.connect() as db:
            card_names={r['name'] for r in self.accounts.list() if r.get('card_id')}
            if any(row[2] in card_names or row[5] in card_names for row in rows):
                return 'Este arquivo contém movimentos financeiros de cartão. Parcelas, faturas e vínculos não são reconstruídos pelo importador comum; para mudar de base, use o backup completo.'
            for original,mid,tid in db.execute('SELECT original_reference,movement_id,transfer_id FROM reversals'):
                counter='t:'+str(tid) if tid else 'm:'+str(mid)
                if original in exported or counter in exported:
                    return 'CSV/Excel exporta os movimentos financeiros. Para preservar os vínculos e o histórico dos estornos ao mudar de base, use o backup completo.'
        return ''

    @staticmethod
    def formula_like(value):
        return isinstance(value,str) and (value.lstrip().startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')))

    def planning_rows(self,query,scope):
        filters={key:query[key] for key in ('account_id',) if key in query}
        category=query.get('category',[''])[0]
        if category:filters['category_id']=[category]
        if scope=='planned':filters.update(start=query.get('start',['']),end=query.get('end',['']))
        with self.accounts.write_lock,self.accounts.mutation() as db:
            service=PlanningSearch(self.accounts,MovementSearch.text);service.PAGE_SIZE=ImportFiles.MAX_ROWS+1
            report=service.report(filters,scope)
            if len(report['rows'])>ImportFiles.MAX_ROWS or report['next']:raise ValueError('Selecione até 2.000 planejamentos por arquivo.')
            if not report['rows']:raise ValueError('Não há planejamentos nesta seleção.')
            accounts={r['id']:r['name'] for r in self.accounts.list()};categories={r['id']:r for r in self.accounts.categories()}
            card_accounts={r['id'] for r in self.accounts.list() if r.get('card_id')}
            if any(r['account_id'] in card_accounts or r.get('destination_id') in card_accounts for r in report['rows']):
                raise ValueError('A seleção contém compras de cartão. Use backup completo para preservar parcelas, faturas e vínculos; filtre uma conta bancária para exportar outros planejamentos.')
            people={r['id']:r['name'] for r in self.accounts.contacts.list()};methods={r['id']:r['name'] for r in self.accounts.payment_methods.list()}
            origin=db.execute('SELECT value FROM export_identity WHERE id=1').fetchone()[0];rows=[]
            for row in report['rows']:
                transfer=row['kind']=='transfer';aid=row.get('source_id',row['account_id']);child=categories.get(row.get('category_id'));root=categories.get(child['parent_id']) if child and child['parent_id'] else child
                reference=row.get('occurrence');identity=(('t' if reference['kind']=='transfer' else 'r')+':'+str(reference['recurrence_id'])+':'+str(reference['number'])) if reference else row['search_key']
                rows.append([row['day'] or '',{'income':'receita','expense':'despesa','transfer':'transferencia'}[row['kind']],accounts[aid],row['description'],StatementExport.decimal(abs(row['cents'])),accounts[row['destination_id']] if transfer else '',root['name'] if root else '',child['name'] if child and child['parent_id'] else '',people.get(row.get('contact_id'),''),methods.get(row.get('payment_method_id'),''),f'cf:{origin}:p:{identity}',{0:'a_definir',1:'previsto',2:'confirmado'}[row['state']],'','','planejado'])
            return rows,query.get('start',[''])[0],query.get('end',[''])[0]

    def rows(self,query,with_states=False):
        start,end=query.get('start',[''])[0],query.get('end',[''])[0]
        if not start or not end:raise ValueError('Selecione início e fim do período de exportação.')
        value=query.get('account_id',[''])[0]
        with self.accounts.write_lock,self.accounts.mutation() as db:
            account_rows=self.accounts.list();accounts={r['id']:r['name'] for r in account_rows}
            if value and (not value.isdecimal() or int(value) not in accounts):raise ValueError('Conta não encontrada.')
            categories={r['id']:r for r in self.accounts.categories()}
            selected=filter_statement(self.accounts.statement(int(value) if value else None),list(categories.values()),start,end,query.get('category',[None])[0])
            people={r['id']:r['name'] for r in self.accounts.contacts.list()}
            methods={r['id']:r['name'] for r in self.accounts.payment_methods.list()}
            transfers={r['id']:r for r in self.accounts.transfers.list() if not r['deleted']}
            origin=db.execute('SELECT value FROM export_identity WHERE id=1').fetchone()[0]
            states={(('t',r[1]) if r[1] else ('m',r[0])):r[2:] for r in db.execute('SELECT movement_id,transfer_id,state,expected_day,reconciled_day FROM lifecycle_entries WHERE realized_day IS NOT NULL') } if with_states else {}
            rows=[];seen=set()
            for row in selected['rows']:
                if row['opening']:continue
                transfer_id=row.get('transfer_id')
                if transfer_id:
                    if transfer_id in seen:continue
                    seen.add(transfer_id);t=transfers[transfer_id]
                    values=[t['day'],'transferencia',accounts[t['source_id']],t['description'],StatementExport.decimal(t['cents']),accounts[t['destination_id']],'','','',methods.get(t['payment_method_id'],''),f'cf:{origin}:t:{transfer_id}']
                else:
                    child=categories.get(row.get('category_id'))
                    root=categories.get(child['parent_id']) if child and child['parent_id'] else child
                    values=[row['day'],'receita' if row['cents']>0 else 'despesa',row['account'],row['description'],StatementExport.decimal(abs(row['cents'])),'',root['name'] if root else '',child['name'] if child and child['parent_id'] else '',people.get(row.get('contact_id'),''),methods.get(row.get('payment_method_id'),''),f"cf:{origin}:m:{row['id']}"]
                if with_states:
                    state,expected,proof=states.get(('t',transfer_id) if transfer_id else ('m',row['id']),(2,values[0],None))
                    values.extend(['conciliado' if state==3 else 'confirmado',expected or values[0],proof or ''])
                rows.append(values)
                if len(rows)>ImportFiles.MAX_ROWS:raise ValueError('Selecione um período menor: o padrão de importação aceita até 2.000 operações.')
            if not rows:raise ValueError('Não há operações realizadas para exportar nesta seleção.')
            return rows,selected['start'],selected['end']

    def report(self,query):
        format=query.get('format',['csv'])[0]
        if format not in ('csv','xlsx','csv_states','xlsx_states','csv_plans','xlsx_plans','csv_undated','xlsx_undated'):raise ValueError('Escolha CSV ou Excel .xlsx.')
        with_states=format.endswith('_states');planned=format.endswith(('_plans','_undated'));undated=format.endswith('_undated');format=format.split('_')[0]
        columns=ImportFiles.ALL_COLUMNS if planned else ImportFiles.STATE_FORMAT_COLUMNS if with_states else ImportFiles.COLUMNS
        rows,start,end=self.planning_rows(query,'undated' if undated else 'planned') if planned else self.rows(query,with_states)
        if format=='csv':
            if any(self.formula_like(value) for row in rows for index,value in enumerate(row) if index!=4):
                raise ValueError('A seleção contém texto que o Excel poderia interpretar como fórmula. Escolha Excel (.xlsx) para exportar o texto original com segurança.')
            stream=io.StringIO(newline='');writer=csv.writer(stream,delimiter=';',lineterminator='\r\n')
            writer.writerow(columns);writer.writerows(rows)
            raw=stream.getvalue().encode('utf-8-sig');mime='text/csv;charset=utf-8'
        else:
            date_indexes=[i for i,name in enumerate(columns) if name in ('data','data_prevista','data_conferencia')]
            typed_rows=[]
            for row in rows:
                values=list(row);values[4]=int(values[4].replace(',',''))/100
                for i in date_indexes:values[i]=date.fromisoformat(values[i]) if values[i] else None
                typed_rows.append(values)
            raw=write_excel(columns,typed_rows,date_columns=[i+1 for i in date_indexes],amount_column=5,
                            widths=(14,18,28,52,18,28,24,24,28,24,62,18,18,20,18)[:len(columns)])
            mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        if len(raw)>ImportFiles.MAX_BYTES:raise ValueError('O arquivo ultrapassa 2 MB. Selecione um período menor.')
        filename=('planejamentos_sem_data' if undated else f'previsoes_{start}_{end}' if planned else f'lancamentos_{start}_{end}'+('_estados' if with_states else ''))+f'.{format}'
        return dict(filename=filename,content=base64.b64encode(raw).decode('ascii'),encoding='base64',mime=mime,rows=len(rows),notice='' if planned else self.reversal_notice(rows))
