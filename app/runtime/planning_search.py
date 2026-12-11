"""Busca limitada de previsões, sem materializar ocorrências ou calcular saldos."""
import re
from datetime import date


MOVEMENT_COLUMN_FILTERS = (
    'column_day', 'column_description', 'column_account', 'column_category', 'column_state', 'column_amount',
)


def movement_column_filters(one, normalize):
    values = {key: one(key) for key in MOVEMENT_COLUMN_FILTERS}
    if any(len(value)>160 for value in values.values()):
        raise ValueError('Filtro de coluna: máximo de 160 caracteres.')
    if not any(values.values()):
        return values
    from card_statement import CardStatement

    values['column_day'] = CardStatement.date_query(values['column_day'])
    values['column_amount'] = CardStatement.money_query(values['column_amount'])
    for key in MOVEMENT_COLUMN_FILTERS[1:-1]:
        values[key] = normalize(values[key])
    return values


def search_amount(accounts, value):
    if re.fullmatch(r'[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2}', value):
        value = value.replace('.', '')
    if not re.fullmatch(r'[0-9]+(?:[.,][0-9]{1,2})?', value):
        if value.startswith('-'):
            raise ValueError('Filtre o módulo do valor, sem sinal negativo.')
        raise ValueError('Informe um valor em reais, como 1.234,56.')
    return accounts.parse_amount(value)


class PlanningSearch:
    PAGE_SIZE=50
    MAX_ROWS=20000

    def __init__(self,accounts,normalize):self.accounts=accounts;self.normalize=normalize

    def dated_rows(self, first, last, account_id=None, selection=None):
        start,end=first.isoformat(),last.isoformat()
        month=first.replace(day=1)
        while month<=last:
            for service,prefix in ((self.accounts.recurrences,'r'),(self.accounts.transfer_recurrences,'t')):
                if selection is not None and not selection.startswith(prefix+':'):continue
                for row in service.scheduled(month.isoformat()[:7],pending_only=True):
                    if row['realized'] or row['canceled'] or not row['active'] or not start<=row['due']<=end:continue
                    search_key=f'{prefix}:{row["id"]}:{row["number"]}'
                    if selection is None or search_key==selection:
                        yield dict(row,expected_day=row['due'],search_key=search_key)
            if month.year==9999 and month.month==12:break
            month=date(month.year+(month.month==12),month.month%12+1,1)
        if selection is None or selection.startswith('e:'):
            for row in self.accounts.entry_lifecycle.forecasts(start,end,account_id):
                if selection is None or selection=='e:'+str(row['id']):
                    yield dict(row,entry_id=row['id'],search_key='e:'+str(row['id']))

    def report(self,query,scope,*,comparison=None,selection=None,comparison_filter=None):
        from card_statement import CardStatement

        def one(key):
            value=query.get(key,[''])
            if not isinstance(value,list) or len(value)!=1 or not isinstance(value[0],str):raise ValueError('Filtro inválido: '+key)
            return value[0].strip()
        needle=one('q')
        columns=movement_column_filters(one,self.normalize)
        has_columns=any(columns.values())
        if len(needle)>160:raise ValueError('Busca: máximo de 160 caracteres.')
        if one('movement_id') or one('before_id'):raise ValueError('ID do lançamento realizado não se aplica a previsões.')
        start,end=one('start'),one('end')
        if scope=='undated':
            if start or end:raise ValueError('A definir sem data não utiliza período.')
        else:
            try:first,last=date.fromisoformat(start),date.fromisoformat(end)
            except ValueError:raise ValueError('Informe início e fim para buscar previsões.') from None
            if first.isoformat()!=start or last.isoformat()!=end or last<first or (last-first).days>=366:raise ValueError('Selecione até 366 dias para buscar previsões.')
        ids={}
        for key in ('account_id','contact_id','method_id'):
            value=one(key)
            if value=='none' and key in ('contact_id','method_id'):
                ids[key]='none'
                continue
            if value and not re.fullmatch(r'[1-9]\d{0,17}',value):raise ValueError('Identificador inválido: '+key)
            ids[key]=int(value) if value else None
        category=one('category_id')
        if category and category!='none' and not re.fullmatch(r'[1-9]\d{0,17}',category):raise ValueError('Categoria inválida.')
        kind=one('kind')
        if kind and kind not in ('income','expense','transfer'):raise ValueError('Tipo inválido.')
        state=one('state')
        allowed=('0',) if scope=='undated' else ('0','1','2')
        if state and state not in allowed:raise ValueError('Estado incompatível com o planejamento selecionado.')
        amounts={}
        for key in ('minimum','maximum'):
            value=one(key)
            if value:
                amounts[key]=search_amount(self.accounts,value)
        if amounts.get('minimum',0)>amounts.get('maximum',float('inf')):raise ValueError('Valor mínimo maior que o máximo.')
        before_day,before_key=one('before_day'),one('before_key')
        if before_day or before_key:
            if not re.fullmatch(r'(?:e:[1-9]\d*|[rt]:[1-9]\d*:[1-9]\d*)',before_key):raise ValueError('Página inválida.')
            if scope=='undated':
                if before_day:raise ValueError('Página inválida.')
            else:
                try:valid=date.fromisoformat(before_day).isoformat()==before_day
                except ValueError:valid=False
                if not valid:raise ValueError('Página inválida.')
        with self.accounts.write_lock:
            rows=[]
            if scope=='undated':
                with self.accounts.connect() as db:
                    identities=db.execute('''SELECT e.id FROM lifecycle_entries e WHERE e.realized_day IS NULL AND e.deleted=0 AND e.expected_day IS NULL
                    AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o LEFT JOIN recurrences r ON r.id=o.recurrence_id LEFT JOIN transfer_recurrences t ON t.id=o.transfer_recurrence_id WHERE o.entry_id=e.id AND COALESCE(r.active,t.active,0)=0)
                    ORDER BY e.id LIMIT ?''',(self.MAX_ROWS+1,)).fetchall()
                    rows=[dict(self.accounts.entry_lifecycle._get(db,r[0]),entry_id=r[0],search_key='e:'+str(r[0])) for r in identities]
            else:
                for row in self.dated_rows(first,last,ids['account_id'],selection):
                    rows.append(row)
                    if len(rows)>self.MAX_ROWS:raise ValueError('Há muitas previsões. Reduza o período da busca.')
            if len(rows)>self.MAX_ROWS:raise ValueError('Há muitos planejamentos. Refine os filtros ou defina datas.')
            names={r['id']:r['name'] for r in self.accounts.list()}
            categories={r['id']:r for r in self.accounts.categories()}
            result=[]
            for row in rows:
                aid=row.get('source_id',row['account_id']);destination=row.get('destination_id');is_transfer=row['kind']=='transfer'
                if comparison and (aid,destination) != comparison[1:3]:
                    continue
                state_value=row.get('state',1)
                if needle and self.normalize(needle) not in self.normalize(row['description']):continue
                if kind and row['kind']!=kind or state and state_value!=int(state):continue
                if ids['account_id'] is not None and ids['account_id'] not in (aid,destination):continue
                if ids['contact_id'] is not None and (row.get('contact_id') or 'none')!=ids['contact_id']:continue
                if ids['method_id'] is not None and (row.get('payment_method_id') or 'none')!=ids['method_id']:continue
                cid=row.get('category_id')
                classification = categories.get(cid, {})
                if category=='none' and (cid is not None or is_transfer):continue
                if category and category!='none' and cid!=int(category) and classification.get('parent_id')!=int(category):continue
                cents=abs(row['cents'])
                if cents<amounts.get('minimum',0) or cents>amounts.get('maximum',float('inf')):continue
                if comparison_filter is not None and not comparison_filter(row,cents):continue
                day=row.get('expected_day') or ''
                if before_key and (day,row['search_key'])>=(before_day,before_key):continue
                account=names.get(aid,'Conta')+(' → '+names.get(destination,'Conta') if is_transfer else '')
                signed=cents*(-1 if row['kind']=='expense' or is_transfer and ids['account_id']==aid else 1)
                state_label={0:'A definir',1:'Previsto',2:'Confirmado · previsto'}[state_value]
                label=classification.get('label')
                if has_columns and any(query and query not in text for query,text in (
                    (columns['column_day'],'/'.join(reversed(day.split('-'))) if day else '—'),
                    (columns['column_description'],self.normalize(row['description'])),
                    (columns['column_account'],self.normalize(account)),
                    (columns['column_category'],self.normalize(label or '—')),
                    (columns['column_state'],self.normalize(state_label)),
                    (columns['column_amount'],CardStatement.money_search(signed)),
                )):
                    continue
                result.append(dict(row,day=day or None,account=account,cents=signed,category=label,state=state_value,state_label=state_label,planned=True))
            if comparison:
                reference_day = comparison[0]
                result.sort(key=lambda row:(abs((date.fromisoformat(row['day'])-reference_day).days),
                                            self.normalize(row['description']).strip()!=comparison[3],
                                            row['day'],row['search_key']))
            else:
                result.sort(key=lambda r:(r['day'] or '',r['search_key']),reverse=True)
            more=len(result)>self.PAGE_SIZE;result=result[:self.PAGE_SIZE]
            return dict(rows=result,next=dict(before_day=result[-1]['day'] or '',before_key=result[-1]['search_key']) if more else None,scope=scope)

