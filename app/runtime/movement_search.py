"""Consulta paginada de realizados; não recalcula saldos nem altera registros."""
import re
import database_backend as sqlite3
import unicodedata
from datetime import date
from planning_search import PlanningSearch, movement_column_filters, search_amount


class MovementSearch:
    PAGE_SIZE=50

    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def text(value):
        return ''.join(c for c in unicodedata.normalize('NFD',str(value or '').casefold()) if not unicodedata.combining(c))

    @staticmethod
    def filter_text(value):
        return ' '.join(MovementSearch.text(value).split())

    def report(self,query):
        def one(key):
            values=query.get(key,[''])
            if not isinstance(values,list) or len(values)!=1 or not isinstance(values[0],str):raise ValueError('Filtro inválido: '+key)
            return values[0].strip()
        scope=one('scope')
        if scope in ('planned','undated'):return PlanningSearch(self.accounts,self.filter_text).report(query,scope)
        if scope not in ('','realized'):raise ValueError('Selecione um conjunto de lançamentos válido.')
        clauses=['m.deleted=0'];params=[]
        needle=one('q')
        if len(needle)>160:raise ValueError('Busca: máximo de 160 caracteres.')
        if needle:
            # 1.0089 r11 (P_LOTE15_01): a busca pelo apelido do ativo também encontra os lançamentos com o nome completo.
            with self.accounts.connect() as probe:
                nicknames=bool(probe.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_asset_nicknames'").fetchone())
            if nicknames:
                clauses.append('''instr(search_text(m.description),?)>0 OR EXISTS (SELECT 1 FROM investment_asset_nicknames n
                    JOIN investment_assets a ON a.id=n.asset WHERE instr(search_text(n.nickname),?)>0
                    AND instr(search_text(m.description),search_text(a.name))>0)''');params+=[self.filter_text(needle)]*2
            else:clauses.append('instr(search_text(m.description),?)>0');params.append(self.filter_text(needle))
        columns=movement_column_filters(one,self.filter_text)
        category_label="COALESCE(parent.name || ' / ','') || COALESCE(c.name,'Sem categoria')"
        state_label="CASE WHEN e.state=3 THEN 'Conciliado' ELSE 'Confirmado · realizado' END"
        for key,expression in (
            ('column_day',"strftime('%d/%m/%Y',m.day)"),
            ('column_description','search_text(m.description)'),
            ('column_account','search_text(a.name)'),
            ('column_category','search_text('+category_label+')'),
            ('column_state','search_text('+state_label+')'),
            ('column_amount','search_money(m.cents)'),
        ):
            if columns[key]:
                clauses.append(f'instr({expression},?)>0')
                params.append(columns[key])
        start,end=one('start'),one('end')
        for key,value,operator in [('Data inicial',start,'>='),('Data final',end,'<=')]:
            if value:
                try:parsed=date.fromisoformat(value)
                except ValueError:raise ValueError(key+' inválida.') from None
                if parsed.isoformat()!=value:raise ValueError(key+' inválida.')
                clauses.append('m.day'+operator+'?');params.append(value)
        if start and end and start>end:raise ValueError('Data inicial posterior à final.')
        for key,column in [('account_id','m.account_id'),('contact_id','m.contact_id'),('method_id','m.payment_method_id'),('movement_id','m.id')]:
            value=one(key)
            if value:
                if value=='none' and key in ('contact_id','method_id'):
                    clauses.append(column+' IS NULL')
                    continue
                if not re.fullmatch(r'[1-9]\d{0,17}',value):raise ValueError('Identificador inválido: '+key)
                clauses.append(column+'=?');params.append(int(value))
        category=one('category_id')
        if category:
            if category=='none':clauses.append('COALESCE(rv.category_id,m.category_id) IS NULL AND m.transfer_id IS NULL')
            elif re.fullmatch(r'[1-9]\d{0,17}',category):
                clauses.append('(c.id=? OR c.parent_id=?)');params.extend([int(category)]*2)
            else:raise ValueError('Categoria inválida.')
        kind=one('kind')
        if kind:
            if kind not in ('income','expense','transfer'):raise ValueError('Tipo inválido.')
            clauses.append('m.transfer_id IS NOT NULL' if kind=='transfer' else 'm.transfer_id IS NULL AND m.cents'+('>0' if kind=='income' else '<0'))
        state=one('state')
        if state:
            if state not in ('2','3'):raise ValueError('A busca de realizados admite Confirmado ou Conciliado.')
            clauses.append('COALESCE(e.state,2)=?');params.append(int(state))
        amounts={}
        for key,operator in [('minimum','>='),('maximum','<=')]:
            value=one(key)
            if value:
                amount=search_amount(self.accounts,value)
                amounts[key]=amount;clauses.append('abs(m.cents)'+operator+'?');params.append(amount)
        if 'minimum' in amounts and 'maximum' in amounts and amounts['minimum']>amounts['maximum']:raise ValueError('Valor mínimo maior que o máximo.')
        before_day,before_id=one('before_day'),one('before_id')
        if before_day or before_id:
            try:valid=date.fromisoformat(before_day).isoformat()==before_day
            except ValueError:valid=False
            if not valid or not re.fullmatch(r'[1-9]\d{0,17}',before_id):raise ValueError('Página inválida.')
            clauses.append('(m.day<? OR (m.day=? AND m.id<?))');params.extend([before_day,before_day,int(before_id)])
        sql='''SELECT m.id,m.account_id,a.name AS account,m.description,m.day,m.cents,
        COALESCE(rv.category_id,m.category_id) AS category_id,m.contact_id,m.payment_method_id,m.transfer_id,m.recurrence_id,m.occurrence_number,
        r.count AS recurrence_count,t.transfer_recurrence_id,t.occurrence_number AS transfer_occurrence_number,tr.count AS transfer_recurrence_count,
        COALESCE(parent.name || ' / ','') || COALESCE(c.name,'Sem categoria') AS category,person.name AS contact,method.name AS method,
        CASE WHEN m.transfer_id IS NOT NULL THEN 'transfer' WHEN m.cents>0 THEN 'income' ELSE 'expense' END AS kind,
        COALESCE(e.state,2) AS state,e.id AS entry_id,e.revision,
        t.source_id,t.destination_id,p.id AS card_payment_id,
        CASE WHEN t.id IS NULL THEN 'm:'||m.id ELSE 't:'||t.id END AS reversal_reference,
        COALESCE(rv.id,(SELECT reversal.id FROM reversals reversal WHERE reversal.transfer_id=t.id)) AS reversal_id,
        EXISTS(SELECT 1 FROM reversals linked WHERE linked.original_reference=
            CASE WHEN t.id IS NULL THEN 'm:'||m.id ELSE 't:'||t.id END
            AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=linked.id)) AS has_linked_reversal,
        CASE WHEN e.state=3 THEN 'Conciliado' ELSE 'Confirmado · realizado' END AS state_label
        FROM movements m JOIN accounts a ON a.id=m.account_id
        LEFT JOIN reversals rv ON rv.movement_id=m.id LEFT JOIN categories c ON c.id=COALESCE(rv.category_id,m.category_id) LEFT JOIN categories parent ON parent.id=c.parent_id LEFT JOIN contacts person ON person.id=m.contact_id
        LEFT JOIN payment_methods method ON method.id=m.payment_method_id
        LEFT JOIN recurrences r ON r.id=m.recurrence_id LEFT JOIN transfers t ON t.id=m.transfer_id
        LEFT JOIN transfer_recurrences tr ON tr.id=t.transfer_recurrence_id
        LEFT JOIN card_payments p ON p.transfer_id=t.id
        LEFT JOIN lifecycle_entries e ON (m.transfer_id IS NOT NULL AND e.transfer_id=m.transfer_id)
          OR (m.transfer_id IS NULL AND e.movement_id=m.id)
        WHERE '''+' AND '.join('('+v+')' for v in clauses)+' ORDER BY m.day DESC,m.id DESC LIMIT ?'
        with self.accounts.connect() as db:
            cursor=db.cursor()
            cursor.row_factory=sqlite3.Row
            db.create_function('search_text',1,self.filter_text,deterministic=True)
            if columns['column_amount']:
                from card_statement import CardStatement
                db.create_function('search_money',1,CardStatement.money_search,deterministic=True)
            rows=[dict(row) for row in cursor.execute(sql,params+[self.PAGE_SIZE+1])]
        more=len(rows)>self.PAGE_SIZE;rows=self.accounts.annotate_cards(rows[:self.PAGE_SIZE])
        return dict(rows=rows,next=dict(before_day=rows[-1]['day'],before_id=rows[-1]['id']) if more else None,scope='realized')
