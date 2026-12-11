from card_schedule import CardSchedule
"""Consulta por competência da fatura; não altera operações ou calendário."""
from datetime import date
import json
import re
from card_invoices import CardInvoices
from movement_search import MovementSearch


class CardStatement:
    KIND_LABELS = {
        'payment': 'Pagamento de fatura',
        'purchase': 'Compra',
        'recurring': 'Compra recorrente',
        'credit': 'Estorno de compra',
        'invoice_refund': 'Estorno de fatura',
        'opening': 'Saldo anterior',
        'credit_in': 'Crédito recebido',
        'credit_out': 'Crédito transferido',
    }

    @staticmethod
    def money_search(cents):
        if cents is None:
            return '—'
        units, remainder = divmod(abs(cents), 100)
        sign = '-' if cents < 0 else '+' if cents > 0 else ''
        return f'{sign}{units},{remainder:02d}'

    @staticmethod
    def money_query(value):
        query = ''.join(value.casefold().split()).replace('r$', '').replace('−', '-')
        if re.fullmatch(r'[+-]?[0-9]+\.[0-9]{1,2}',query):
            return query.replace('.',',')
        return query.replace('.','')

    @staticmethod
    def date_query(value):
        query=value.strip()
        if re.fullmatch(r'[0-9]{6}|[0-9]{8}', query):
            query=f'{query[:2]}/{query[2:4]}/{query[4:]}'
        if re.fullmatch(r'(?:[0-9]{1,2}/[0-9]{1,2}/[0-9]{2,4}|[0-9]{4}-[0-9]{2}-[0-9]{2})', query):
            from interchange_states import day
            try:
                return date.fromisoformat(day(query,'a data')).strftime('%d/%m/%Y')
            except ValueError:
                pass
        return query

    @staticmethod
    def search_text(value):
        return MovementSearch.filter_text(value)

    @staticmethod
    def installment_data(db, ids):
        from card_terms import CardTerms
        from card_fixed_series import CardFixedSeries
        from card_import_parts import CardImportParts

        recurring = bool(db.execute("SELECT 1 FROM sqlite_master WHERE name='card_recurring_purchases'").fetchone())
        fixed = CardFixedSeries.enabled(db)
        terms, occurrences = {}, {}
        ids = sorted(set(ids))
        for offset in range(0, len(ids), 500):
            batch = ids[offset:offset + 500]
            marks = ','.join('?' for _ in batch)
            terms.update(CardTerms.all(db, batch))
            for pid, part in CardImportParts.labels(db, batch).items():
                terms.setdefault(pid, {})['imported_part'] = part[:2]
            if recurring:
                for pid, number, count in db.execute(
                    'SELECT x.purchase_id,x.number,s.count FROM card_recurring_purchases x '
                    'JOIN card_recurring_series s ON s.id=x.series_id WHERE x.purchase_id IN ('+marks+')', batch):
                    occurrences[pid] = (number, count, None)
            if fixed:
                for pid, series_id, number in db.execute(
                    'SELECT purchase_id,series_id,number FROM card_fixed_instances WHERE purchase_id IN ('+marks+')', batch):
                    occurrences[pid] = (number, None, series_id)
        return terms, occurrences

    @staticmethod
    def installment(kind, identity, purchase_id, number, total, terms, occurrences):
        if kind == 'recurring':
            return number, total, (number, None, identity)
        if kind == 'purchase':
            term = terms.get(purchase_id, {})
            if total==1 and term.get('installment_total',1)==1 and term.get('imported_part'):
                return *term['imported_part'], occurrences.get(purchase_id)
            number += term.get('first_installment', 1) - 1
            total = term.get('installment_total', total)
        return number, total, occurrences.get(purchase_id)

    @staticmethod
    def installment_label(kind, number, total, occurrence):
        if occurrence and occurrence[0]:
            count = occurrence[1] if occurrence[1] is not None else '∞'
            return f'Fixa {occurrence[0]}/{count}'
        return f'{number}/{total}' if kind == 'purchase' else '—'

    @staticmethod
    def build(db,card_id,month,offset=0,q="",state="",order="asc",include_planned=False, day_query="", due_query="", kind_query="", amount_query="", balance_query="", installment_query="", card_query="", category_query="", contact_query=""):
        own=not db.in_transaction
        if own:db.execute('BEGIN')
        try:return CardStatement._build(db,card_id,month,offset,q,state,order,include_planned,day_query,due_query,kind_query,amount_query,balance_query,installment_query,card_query,category_query,contact_query)
        finally:
            if own:db.rollback()

    @staticmethod
    def _build(db, card_id, month, offset=0, q="", state="", order="asc", include_planned=False, day_query="", due_query="", kind_query="", amount_query="", balance_query="", installment_query="", card_query="", category_query="", contact_query=""):
        if type(include_planned) is not bool:raise ValueError('Modo de saldo inválido.')
        if not isinstance(q,str) or len(q)>160 or state not in ('','planned','confirmed','reconciled') or order not in ('asc','desc','chronological','chronological_desc'):
            raise ValueError('Filtros da fatura inválidos.')
        grouped = order not in ('chronological','chronological_desc')
        if not grouped:order='desc' if order=='chronological_desc' else 'asc'
        search_text=CardStatement.search_text
        db.create_function('card_search_text',1,search_text,deterministic=True)
        db.create_function('card_kind_label', 1, lambda kind: CardStatement.KIND_LABELS.get(kind, 'Outro'), deterministic=True)
        db.create_function('card_money_search', 1, CardStatement.money_search, deterministic=True)
        first = date.fromisoformat(month + '-01')
        following = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        if type(offset) is not int or not 0 <= offset <= 100000:
            raise ValueError('Página inválida.')
        from card_fixed_series import CardFixedSeries
        virtual=CardFixedSeries.virtual(db,card_id,first.isoformat(),following.isoformat())
        report = CardInvoices.build(db, card_id, first.isoformat(), following.isoformat(),virtual_rows=virtual)
        params = dict(card=card_id, start=first.isoformat(), end=following.isoformat(), offset=offset,q=search_text(q),state={'':'','planned':'Previsto','confirmed':'Confirmado','reconciled':'Conciliado'}[state])
        params['include_planned']=int(include_planned)
        params.update(day_query=CardStatement.date_query(day_query), due_query=CardStatement.date_query(due_query))
        params['kind_query'] = search_text(kind_query)
        params['amount_query'] = CardStatement.money_query(amount_query)
        params['balance_query'] = CardStatement.money_query(balance_query)
        params['installment_query'] = search_text(installment_query)
        params['card_matches'] = 1
        if card_filter:=search_text(card_query):
            name = db.execute('SELECT a.name FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?', (card_id,)).fetchone()
            params['card_matches'] = int(bool(name and card_filter in search_text(name[0])))
        column_filters = ' AND :card_matches=1 '
        for key, expression in (
            ('day_query', "COALESCE(strftime('%d/%m/%Y',items.day),'')"),
            ('due_query', "COALESCE(strftime('%d/%m/%Y',items.due),'')"),
            ('kind_query', 'card_search_text(card_kind_label(items.kind))'),
            ('amount_query', 'card_money_search(items.cents)'),
            ('balance_query', 'card_money_search(items.balance_cents)'),
        ):
            if params[key]:
                column_filters += f' AND instr({expression},:{key})>0 '
        if params['installment_query']:
            column_filters += " AND instr(card_installment_label(items.kind,items.id,items.purchase_id,items.number,items.total),:installment_query)>0 "
        params['category_query'] = search_text(category_query)
        params['contact_query'] = search_text(contact_query)
        if params['category_query']:
            column_filters += ''' AND EXISTS(
                SELECT 1 FROM categories c LEFT JOIN categories parent ON parent.id=c.parent_id
                WHERE c.id=items.category_id
                  AND instr(card_search_text(COALESCE(parent.name || ' / ','') || c.name),:category_query)>0)
            '''
        if params['contact_query']:
            column_filters += ''' AND EXISTS(
                SELECT 1 FROM contacts contact
                WHERE contact.id=COALESCE(
                    (SELECT entry.contact_id FROM card_purchases purchase
                     JOIN lifecycle_entries entry ON entry.id=purchase.entry_id WHERE purchase.id=items.purchase_id),
                    (SELECT occurrence.contact_id FROM virtual occurrence
                     WHERE items.kind='recurring' AND occurrence.id=items.id
                       AND occurrence.number=items.number AND occurrence.due=items.due))
                  AND instr(card_search_text(contact.name),:contact_query)>0)
            '''
        params['virtual']=json.dumps(virtual,ensure_ascii=False)
        schedule = CardSchedule.sql(db)
        # O calendário realizado prevalece sobre o previsto. A seleção é feita
        # no banco pela data da fatura, nunca nas últimas 50 compras da tela.
        count=CardSchedule.count_sql(db)
        query = '''WITH virtual AS (SELECT json_extract(value,'$.kind') kind,json_extract(value,'$.id') id,
            json_extract(value,'$.number') number,json_extract(value,'$.day') day,json_extract(value,'$.due') due,
            json_extract(value,'$.description') description,json_extract(value,'$.cents') cents,
            json_extract(value,'$.state') state,json_extract(value,'$.category_id') category_id,
            NULL total,NULL purchase_id,NULL payment_id,json_extract(value,'$.member_id') member_id,
            json_extract(value,'$.contact_id') contact_id FROM json_each(:virtual)),items(kind,id,number,day,due,description,cents,state,category_id,total,purchase_id,payment_id) AS (
            SELECT 'purchase',p.id,i.number,COALESCE(e.realized_day,e.expected_day),i.due,e.description,-i.cents,
                   CASE WHEN e.realized_day IS NULL THEN 'Previsto' WHEN e.state=3 THEN 'Conciliado' ELSE 'Confirmado' END,
                   e.category_id,'''+count+''',p.id,NULL
            FROM ''' + schedule + ''' i JOIN card_purchases p ON p.id=i.purchase_id
            JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.card_id=:card AND e.deleted=0 AND i.due>=:start AND i.due<:end
            UNION ALL
            SELECT 'credit',r.id,a.number,r.day,a.due,'Crédito · '||e.description,a.cents,'Confirmado',e.category_id,NULL,p.id,NULL
            FROM card_refund_allocations a JOIN card_refunds f ON f.reversal_id=a.reversal_id
            JOIN reversals r ON r.id=f.reversal_id JOIN card_purchases p ON p.id=f.purchase_id
            JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.card_id=:card AND a.due>=:start AND a.due<:end
              AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=r.id)
            UNION ALL
            SELECT 'payment',p.id,0,p.day,p.invoice_due,'Pagamento da fatura',p.cents,
                   CASE WHEN e.state=3 THEN 'Conciliado' ELSE 'Confirmado' END,NULL,NULL,NULL,p.id
            FROM card_payments p JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.card_id=:card AND p.invoice_due>=:start AND p.invoice_due<:end
              AND NOT EXISTS(SELECT 1 FROM card_payment_cancellations x WHERE x.payment_id=p.id)
            UNION ALL
            SELECT 'opening',c.id,0,a.initial_day,d.day,'Saldo anterior',-d.cents,'Confirmado',NULL,NULL,NULL,NULL
            FROM card_opening_dues d JOIN cards c ON c.id=d.card_id JOIN accounts a ON a.id=c.account_id
            WHERE c.id=:card AND d.day>=:start AND d.day<:end
            UNION ALL
            SELECT 'credit_out',a.id,0,substr(a.created_at,1,10),a.source_due,'Crédito transferido para outra fatura',-a.cents,'Confirmado',NULL,NULL,NULL,NULL
            FROM card_credit_applications a WHERE a.card_id=:card AND a.source_due>=:start AND a.source_due<:end
              AND NOT EXISTS(SELECT 1 FROM card_credit_cancellations x WHERE x.application_id=a.id)
            UNION ALL
            SELECT 'credit_in',a.id,0,substr(a.created_at,1,10),a.target_due,'Crédito recebido de outra fatura',a.cents,'Confirmado',NULL,NULL,NULL,NULL
            FROM card_credit_applications a WHERE a.card_id=:card AND a.target_due>=:start AND a.target_due<:end
              AND NOT EXISTS(SELECT 1 FROM card_credit_cancellations x WHERE x.application_id=a.id)
            UNION ALL SELECT kind,id,number,day,due,description,cents,state,category_id,total,purchase_id,payment_id FROM virtual
        ),flow AS (SELECT items.*,CASE WHEN state='Previsto' AND :include_planned=0 THEN NULL ELSE
            sum(CASE WHEN state<>'Previsto' OR :include_planned=1 THEN cents ELSE 0 END)
            OVER(ORDER BY day,kind,id,number,due ROWS UNBOUNDED PRECEDING) END balance_cents FROM items
        ) SELECT * FROM flow items WHERE (:q='' OR instr(card_search_text(items.description),:q)>0) AND (:state='' OR items.state=:state) ''' + column_filters + f'''
        ORDER BY items.day {order},items.kind {order},items.id {order},items.number {order},items.due {order}
        LIMIT 201 OFFSET :offset'''
        columns = ('kind','id','number','day','due','description','cents','state','category_id','total','purchase_id','payment_id','balance_cents')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_invoice_refunds'").fetchone():
            query = query.replace("SELECT 'credit',", """SELECT 'invoice_refund',m.id,0,m.day,r.invoice_due,m.description,m.cents,
                'Confirmado',m.category_id,NULL,NULL,NULL
                FROM card_invoice_refunds r JOIN movements m ON m.id=r.movement_id
                WHERE r.card_id=:card AND m.deleted=0 AND r.invoice_due>=:start AND r.invoice_due<:end
                UNION ALL SELECT 'credit',""", 1)
        member_totals=[]
        prefix=query[:query.index(') SELECT * FROM flow')+1]
        if params['installment_query']:
            candidates = [pid for pid, in db.execute(prefix+' SELECT DISTINCT purchase_id FROM items WHERE purchase_id IS NOT NULL', params)]
            terms, occurrences = CardStatement.installment_data(db, candidates)

            def installment_text(kind, identity, purchase_id, number, total):
                number, total, occurrence = CardStatement.installment(kind, identity, purchase_id, number, total, terms, occurrences)
                return MovementSearch.text(CardStatement.installment_label(kind, number, total, occurrence))

            db.create_function('card_installment_label', 5, installment_text, deterministic=True)
        from card_members import CardMembers
        if CardMembers.enabled(db):
            joins=" LEFT JOIN card_purchase_members pm ON pm.purchase_id=items.purchase_id LEFT JOIN virtual v ON items.kind='recurring' AND v.id=items.id AND v.number=items.number LEFT JOIN card_members m ON m.id=COALESCE(pm.member_id,v.member_id) "
            totals_source = 'flow' if params['balance_query'] else 'items'
            totals=db.execute(prefix+" SELECT COALESCE(m.id,0),COALESCE(m.name,'Fatura'),COALESCE(m.kind,'invoice'),sum(items.cents) FROM "+totals_source+" items "+joins+" WHERE (:q='' OR instr(card_search_text(items.description),:q)>0) AND (:state='' OR items.state=:state) "+column_filters+" GROUP BY m.id,m.name,m.kind",params).fetchall()
            member_totals=[dict(id=i,name=n,kind=k,cents=c) for i,n,k,c in totals]
            query=query.replace('SELECT * FROM flow items WHERE', 'SELECT items.*,m.id,m.name,m.kind FROM flow items '+joins+' WHERE')
            if grouped:query=query.replace('ORDER BY items.day','ORDER BY COALESCE(m.id,0),items.day')
            columns=columns+('member_id','member_name','member_kind')
        rows = [dict(zip(columns, row)) for row in db.execute(query, params)]
        ids=[r['purchase_id'] for r in rows if r['purchase_id']]
        if not params['installment_query']:
            terms, occurrences = CardStatement.installment_data(db, ids)
        for r in rows:
            r['kind_label'] = CardStatement.KIND_LABELS.get(r['kind'], 'Outro')
            r['number'], r['total'], occurrence = CardStatement.installment(
                r['kind'], r['id'], r['purchase_id'], r['number'], r['total'], terms, occurrences)
            r['installment_label'] = CardStatement.installment_label(r['kind'], r['number'], r['total'], occurrence)
            if occurrence is not None:
                r['occurrence_number'], r['occurrence_total'], series_id = occurrence
                if series_id is not None:
                    r['fixed_series_id'] = series_id
        links={}
        imported=set()
        if ids:
            has_revision='revision' in {column[1] for column in db.execute('PRAGMA table_info(lifecycle_entries)')}
            revision_column='e.revision' if has_revision else 'NULL'
            links={pid:(contact,method,revision,expected_day) for pid,contact,method,revision,expected_day in db.execute(
                'SELECT p.id,e.contact_id,e.payment_method_id,'+revision_column+',e.expected_day'+
                ' FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.id IN ('+','.join('?' for _ in ids)+')',ids)}
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='import_records'").fetchone():
                imported={pid for pid, in db.execute("SELECT DISTINCT record_id FROM import_records WHERE kind='expense' AND record_id IN ("+','.join('?' for _ in ids)+')',ids)}
        virtual_links={(v['id'],v['number'],v['due']):(v.get('contact_id'),v.get('payment_method_id')) for v in virtual}
        for r in rows:
            pair=links.get(r['purchase_id'])
            if pair is None:
                contact,method=virtual_links.get((r['id'],r['number'],r['due']),(None,None)) if r['kind']=='recurring' else (None,None)
                pair=(contact,method,None,None)
            r['contact_id'],r['payment_method_id'],r['revision'],r['expected_day']=pair
            r['can_review_refund'] = r['kind']=='purchase' and r['purchase_id'] in imported and r['state']!='Previsto' and r['total']==1
        # 11/12/2026: pagamento de fatura conciliado na própria fatura pelo lançamento do pagamento (status único com o Extrato).
        pays=[r['payment_id'] for r in rows if r['kind']=='payment' and r['payment_id']]
        if pays and 'revision' in {column[1] for column in db.execute('PRAGMA table_info(lifecycle_entries)')}:
            entries={pid:(eid,rev) for pid,eid,rev in db.execute('SELECT p.id,e.id,e.revision FROM card_payments p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.id IN ('+','.join('?' for _ in pays)+')',pays)}
            for r in rows:
                if r['kind']=='payment' and r['payment_id'] in entries:r['entry_id'],r['revision']=entries[r['payment_id']]
        invoices = [r for r in report['invoices'] if r['due'] and params['start'] <= r['due'] < params['end']]
        fields = ('opening_cents','purchase_cents','planned_cents','paid_cents','credit_cents','settlement_credit_cents','total_cents','remaining_cents')
        summary = {field: sum(r[field] for r in invoices) for field in fields}
        return dict(include_planned=include_planned,month=month, card_id=card_id, invoices=invoices, summary=summary,
                    unallocated_opening_cents=report['unallocated_opening_cents'],
                    member_totals=member_totals,grouped=grouped,rows=rows[:200], next_offset=offset+200 if len(rows)>200 else None)
