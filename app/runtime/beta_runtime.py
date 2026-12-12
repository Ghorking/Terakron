from card_schedule import CardSchedule
"""Isolated beta application factory. Secrets come only from trusted startup."""

from contextlib import closing, nullcontext
from base64 import b64encode
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
import json

from app import Accounts
import database_backend
from account_types import AccountTypes
from attachments import Attachments
from account_dates import today_in_sao_paulo
from card_invoices import CardInvoices
from card_purchases import CardPurchases
from card_purchase_export import CardPurchaseExport
from cards import Cards
from connection_registry import ConnectionRegistry
from contacts import Contacts
from encrypted_backups import EncryptedBackups
from entry_lifecycle import EntryLifecycle
import financial_institutions
from payment_methods import PaymentMethods
from statement_export import StatementExport
from movement_search import MovementSearch
from audit_trail import AuditTrail
from beta_imports import BetaImports

from account_http import AccountReadApp
from account_queries import AccountQueries, StatementFilterError
from authorized_finance import AuthorizedFinance
from beta_access_http import BetaAccessApp, EntryLimits
from beta_identity import BetaIdentity
from beta_registration import BetaRegistration
from beta_writes import BetaWrites, BoundAccounts
from beta_pages import BetaPages
from workspace_storage import BootstrapKeys, WorkspaceStorage
from card_credits import CardCredits
from reversals import Reversals
from tenant_policy import TenantPolicy
from secrets import token_hex


class BetaQueries(AccountQueries):
    def attachment_list(self, token, workspace, entry_id):
        from investment_purchase_receipts import list_for
        with self.finance.connection(token, workspace) as db:
            accounts = SimpleNamespace(connect=lambda: nullcontext(db))
            scheduled=list_for(db,entry_id)
            try:
                attachments = Attachments(accounts)
                return attachments.list(attachments.entry_parent(db, entry_id))+scheduled
            except ValueError:
                return scheduled or None

    def attachment_download(self, token, workspace, identity):
        with self.finance.connection(token, workspace) as db:
            accounts = SimpleNamespace(connect=lambda: nullcontext(db))
            try:
                _, mime, content = Attachments(accounts).fetch(identity)
            except ValueError:
                from investment_purchase_receipts import download
                scheduled=download(db,identity)
                if not scheduled:
                    from investment_event_receipts import download as event_download  # 1.0089 r7
                    scheduled=event_download(db,identity)
                if not scheduled:return None
                mime,content=scheduled
            extensions = {'application/pdf':'pdf', 'image/jpeg':'jpg'}
            if mime not in extensions:
                return None
            return {'mime':mime, 'content':content, 'filename':'comprovante.'+extensions[mime]}

    def entry_templates(self,token,workspace,scope,query):
        from entry_templates import EntryTemplates
        with self.finance.bound(token,workspace) as (db,context):
            result=EntryTemplates.search(db,context.user_id,scope,query)
            if scope=='ledger':
                from entry_suggestions import history
                result['history']=history(db,query)
            return result

    def budget_suggestion(self,token,workspace,month,category,kind=None):
        with self.finance.bound(token,workspace) as (db,context):
            own=not db.in_transaction
            if own:db.execute('BEGIN')
            try:return BoundAccounts(db,context.user_id,'budget-suggestion').budgets.suggestion(month,category,kind=kind)
            finally:
                if own:db.rollback()

    def card_cycle(self,token,workspace,card_id,day):
        from card_calendar import BillingRules,iso_day
        purchased=iso_day(day)
        with self.finance.connection(token,workspace) as db:
            row=db.execute('SELECT c.closing_day,c.due_day,c.closing_policy,a.active FROM cards c JOIN accounts a ON a.id=c.account_id WHERE c.id=?',(card_id,)).fetchone()
            if not row or not row[3]:raise ValueError('Cartão indisponível.')
            cycle=BillingRules(*row[:3]).cycle_for(purchased)
            return dict(month=cycle.due.strftime('%Y-%m'),due=cycle.due.isoformat(),closing=cycle.closing.isoformat())

    def dashboard(self, token, workspace, start, end):
        from dashboard_report import report
        with self.finance.bound(token,workspace) as (db,context):
            db.execute('BEGIN')
            try:
                return report(db,context.user_id,start,end,today_in_sao_paulo(),
                              self._recurring_rows,self._invoice_forecasts)
            finally:
                db.rollback()

    def dashboard_recent(self, token, workspace, start, end, **filters):
        from dashboard_report import recent_movements
        with self.finance.connection(token,workspace) as db:
            return dict(rows=recent_movements(db,start,end,**filters))

    def wealth_history(self,token,workspace,month,account_id='',start_month=''):
        from wealth_history import WealthHistory
        today = today_in_sao_paulo()
        with self.finance.bound(token,workspace) as (db, context):
            db.execute('BEGIN')
            try:
                result = WealthHistory.report(db,month,account_id,today=today,
                                              start_month=start_month,include_monthly=True)
                result['comparison'] = self._wealth_comparison(db, context.user_id, today, result)
                if not account_id:
                    from wealth_history import composition
                    result['composition'] = composition(db, month, start_month, today)
                return result
            finally:
                db.rollback()

    def _wealth_comparison(self, db, actor, today, history):
        from wealth_history import WealthHistory

        ids=history.get('account_ids',[])
        if len(ids)>1:
            previous=(today.replace(day=1)-timedelta(days=1)).strftime('%Y-%m')
            parts=[self._wealth_comparison(db,actor,today,WealthHistory.report(db,today.strftime('%Y-%m'),str(i),today=today,start_month=previous)) for i in ids]
            comparison=parts[0]
            for index,row in enumerate(comparison['rows']):
                for field in ('realized','planned','projected'):
                    values=[part['rows'][index][field] for part in parts]
                    row[field]=None if any(v is None for v in values) else sum(values)
            return comparison
        account = history['account_id']
        current = today.replace(day=1)
        previous_month = (current - timedelta(days=1)).isoformat()[:7]
        current_month = current.isoformat()[:7]
        balances = {row['month']: row['cents'] for row in history['rows']}
        if not {previous_month, current_month} <= balances.keys():
            baseline = WealthHistory.report(db, current_month, str(account or ''), today=today,
                                             start_month=previous_month)
            balances.update((row['month'], row['cents']) for row in baseline['rows'])
        realized = balances[current_month]
        rows = [dict(month=previous_month, realized=balances[previous_month],
                     planned=None, projected=None)]
        projected = realized
        cards = dict(db.execute('SELECT id,account_id FROM cards'))
        selected_cards = [card for card, owner in cards.items() if account is None or owner == account]
        for offset in (0, 1):
            start_index = current.year * 12 + current.month - 1 + offset
            year, month_index = divmod(start_index, 12)
            following_year, following_index = divmod(start_index + 1, 12)
            start = date(year, month_index + 1, 1).isoformat()
            end = date(following_year, following_index + 1, 1).isoformat()
            current_key = start[:7]
            planned = self._planned_net(db, dict(start=start, end=end, account_id=account))
            planned += sum(item['cents'] for item in self._recurring_rows(db, actor, current_key, account))
            # A fatura transfere saldo entre banco e cartão. Só a compra prevista
            # altera o patrimônio consolidado.
            for card in selected_cards:
                invoices = CardInvoices.for_month(db, card, current_key)['invoices']
                planned -= sum(invoice['planned_cents'] for invoice in invoices
                               if invoice['due'] and start <= invoice['due'] < end)
            if account is not None:
                if selected_cards:
                    planned -= sum(item['cents'] for item in self._invoice_forecasts(db, start, end, None)
                                   if item['card_id'] in selected_cards)
                else:
                    planned += sum(item['cents'] for item in self._invoice_forecasts(db, start, end, account))
            # Saldos de abertura e movimentos já registrados após a data-base
            # também entram no fechamento da competência.
            after_base = max(start, (today + timedelta(days=1)).isoformat())
            booked = db.execute('''SELECT COALESCE(SUM(cents),0) FROM movements
                WHERE deleted=0 AND day>=? AND day<? AND (? IS NULL OR account_id=?)''',
                (after_base, end, account, account)).fetchone()[0]
            opening = db.execute('''SELECT COALESCE(SUM(cents),0) FROM accounts
                WHERE initial_day>=? AND initial_day<? AND (? IS NULL OR id=?)''',
                (after_base, end, account, account)).fetchone()[0]
            if projected is not None:
                projected += planned + booked + opening
            rows.append(dict(month=current_key, realized=realized if offset == 0 else None,
                             planned=planned, projected=projected))
        return dict(as_of=today.isoformat(), rows=rows)

    def session(self,token):
        return self.finance.identity.resume(token)

    def import_result(self, token, workspace, preview_id):
        return BetaImports(self.finance).result(token, workspace, preview_id)

    def import_history(self, token, workspace, scope='ledger', card_id=None, account_id=None):
        with self.finance.bound(token, workspace) as (db, context):
            if scope == 'card':
                card_filter=' AND p.card_id=?' if card_id is not None else ''
                rows = db.execute('''SELECT e.description,e.account_id,e.category_id,e.contact_id,
                           e.payment_method_id,'expense'
                    FROM card_purchases p
                    JOIN lifecycle_entries e ON e.id=p.entry_id
                    JOIN movements m ON m.id=e.movement_id
                    WHERE e.state IN (2,3) AND e.deleted=0 AND m.deleted=0
                      AND (e.category_id IS NOT NULL OR e.contact_id IS NOT NULL)
                      AND NOT EXISTS(SELECT 1 FROM reversals r
                                     WHERE r.movement_id=m.id OR r.original_movement_id=m.id)
                    '''+card_filter+' ORDER BY m.day DESC,m.id DESC LIMIT 2000',
                    (card_id,) if card_id is not None else ()).fetchall()
            else:
                account_filter=' AND m.account_id=?' if account_id is not None else ''
                rows = db.execute('''SELECT m.description,m.account_id,m.category_id,m.contact_id,
                       m.payment_method_id,CASE WHEN m.cents>0 THEN 'income' ELSE 'expense' END
                    FROM movements m JOIN accounts a ON a.id=m.account_id
                    WHERE m.deleted=0 AND m.transfer_id IS NULL
                      AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
                      AND NOT EXISTS(SELECT 1 FROM reversals r
                                     WHERE r.movement_id=m.id OR r.original_movement_id=m.id)
                    '''+account_filter+' ORDER BY m.day DESC,m.id DESC LIMIT 2000',
                    (account_id,) if account_id is not None else ()).fetchall()
            return [dict(description=description,account_id=account,category_id=category,
                         contact_id=contact,payment_method_id=method,kind=kind,
                         transfer_id=None,reversal_id=None,deleted=False)
                    for description,account,category,contact,method,kind in rows]

    def movement_search(self, token, workspace, filters):
        with self.finance.bound(token, workspace) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'movement-search')
            return MovementSearch(accounts).report(filters)

    def audit(self, token, workspace, before=None):
        with self.finance.bound(token, workspace) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'read-audit')
            return AuditTrail(accounts).list(before=before, limit=50)

    def list(self, token, workspace):
        with self.finance.connection(token, workspace) as db:
            accounts = self.domain_list(SimpleNamespace(connect=lambda: nullcontext(db)))
            links = dict(db.execute('SELECT account_id,institution_code FROM account_institutions'))
        for row in accounts:
            if not row.get('card_id'):
                code = links.get(row['id'])
                if code:
                    row['institution_code'] = code
                    row['institution_name'] = financial_institutions.directory().get(code)
                row['account_stamp'] = BetaWrites.account_stamp(row['id'], row['name'],
                    row['initial_cents'], row['initial_day'], row['account_type'], code)
        return accounts

    def cards(self, token, workspace):
        with self.finance.bound(token, workspace) as (db, context):
            return Cards(BoundAccounts(db, context.user_id, 'list-cards')).list()

    def card_members(self,token,workspace,card_id):
        from card_members import CardMembers
        with self.finance.connection(token,workspace) as db:return CardMembers.list(db,card_id)

    def card_fixed_entry(self,token,workspace,series_id,number):
        from card_fixed_series import CardFixedSeries
        with self.finance.connection(token,workspace) as db:
            row=CardFixedSeries.row(db,series_id,number)
            return dict(id=0,card_id=row['card_id'],fixed_series_id=series_id,occurrence_number=number,
                occurrence_total=None,installments=1,first_installment=1,original_cents=row['cents'],member_id=row.get('member_id'),
                allocations=[dict(number=1,cents=row['cents'],closing=row['closing'],due=row['due'])],
                entry=dict(id=None,revision=0,state=1,realized=False,deleted=False,description=row['description'],
                    cents=row['cents'],expected_day=row['purchased'],realized_day=None,category_id=row['category_id'],contact_id=row.get('contact_id'),payment_method_id=row.get('payment_method_id')))

    def card_statement(self, token, workspace, card_id, month, offset=0, **filters):
        from card_statement import CardStatement
        with self.finance.connection(token,workspace) as db:
            own=not db.in_transaction
            if own:db.execute('BEGIN')
            try: return CardStatement.build(db,card_id,month,offset,**filters)
            except ValueError as error: raise StatementFilterError(str(error)) from error
            finally:
                if own:db.rollback()

    def card_invoices(self, token, workspace, card_id, *, after_month=None):
        from card_calendar import anchored_month
        with self.finance.connection(token, workspace) as db:
            try:
                if after_month is None:
                    return CardInvoices.build(db, card_id)
                first = date.fromisoformat(after_month + '-01')
                if not 1900 <= first.year <= 9998:
                    raise ValueError('Selecione um mês válido para consultar as faturas futuras.')
                start = anchored_month(first,1,1)
                end = date.max if start == date(9999,1,1) else anchored_month(start,12,1)
                start_day = start.isoformat()
                report = CardInvoices.build(db,card_id,start=start_day,virtual_period=(start_day,end.isoformat()))
                future = [row for row in report['invoices'] if row['remaining_cents'] or row['planned_cents']]
                return {'invoices':future[:12],'count':len(future)}
            except ValueError as error:
                raise StatementFilterError(str(error)) from error

    def card_purchase(self, token, workspace, purchase_id, *, schedule=False):
        with self.finance.bound(token, workspace) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'read-card-purchase')
            try:
                purchase = CardPurchases(accounts).get(purchase_id)
                if purchase['entry']['deleted']:
                    raise ValueError('Compra excluída.')
                if schedule and purchase.get('imported_part'):
                    from card_import_parts import CardImportParts
                    purchase['imported_schedule']=CardImportParts.schedule(db,purchase_id)
                return purchase
            except ValueError as error:
                raise StatementFilterError(str(error)) from error

    def card_purchases(self, token, workspace, card_id, before=None, *, day_query='', description_query='',
                       state_query='', installment_query='', amount_query=''):
        from card_import_parts import CardImportParts
        from card_statement import CardStatement
        with self.finance.connection(token, workspace) as db:
            if type(card_id) is not int or not 1 <= card_id <= 2**63-1 or (before is not None and (type(before) is not int or not 1 <= before <= 2**63-1)) or not db.execute('SELECT 1 FROM cards WHERE id=?', (card_id,)).fetchone():
                raise StatementFilterError('Cartão não encontrado.')
            filters, joins, match_purchase = '', '', '1'
            needles = tuple(CardStatement.search_text(value) for value in
                            (CardStatement.date_query(day_query),description_query,state_query,
                             installment_query,CardStatement.money_query(amount_query)))
            filtered = any(needles)
            if filtered:
                def purchase_matches(day, description, state, installments, cents):
                    labels=(day[8:10]+'/'+day[5:7]+'/'+day[:4],description,state,installments,
                            CardStatement.money_search(cents))
                    return all(not needle or needle in CardStatement.search_text(label)
                               for needle,label in zip(needles,labels))
                db.create_function('purchase_matches',5,purchase_matches,deterministic=True)
                db.create_function('purchase_state',1,EntryLifecycle.LABELS.get,deterministic=True)
                credit_match = """purchase_matches(r.day,'↳ Crédito: ' || e.description || ' ' || COALESCE(r.reason,'') ||
                    COALESCE(' Cancelado: ' || rx.reason,''),CASE WHEN rx.reason IS NULL THEN 'Crédito'
                    ELSE 'Crédito cancelado' END,'—',r.cents)"""
                installment = "''"
                if installment_query:
                    tables={row[0] for row in db.execute('SELECT name FROM sqlite_schema WHERE type=\'table\'')}
                    total, first = CardSchedule.count_sql(db), '1'
                    if 'card_purchase_terms' in tables:
                        joins += ' LEFT JOIN card_purchase_terms term ON term.purchase_id=p.id '
                        total,first=f'COALESCE(term.total_count,{total})','COALESCE(term.first_number,1)'
                    if CardSchedule.revised(db):
                        joins += ''' LEFT JOIN card_edit_versions latest ON latest.id=(
                            SELECT v.id FROM card_edit_versions v JOIN card_edit_commands command ON command.edit_id=v.id
                            WHERE v.purchase_id=p.id ORDER BY v.id DESC LIMIT 1) '''
                        total=f"CASE WHEN latest.id IS NULL THEN {total} ELSE COALESCE(json_extract(latest.after_json,'$.installment_total'),latest.installments) END"
                        first=f"CASE WHEN latest.id IS NULL THEN {first} ELSE COALESCE(json_extract(latest.after_json,'$.first_installment'),1) END"
                    installment=f"({first}) || '/' || ({total})"
                    if 'card_import_parts' in tables:
                        joins += ' LEFT JOIN card_import_parts part ON part.purchase_id=p.id '
                        installment=f'CASE WHEN ({total})=1 AND part.number IS NOT NULL THEN part.number || \'/\' || part.total ELSE {installment} END'
                    joins += ''' LEFT JOIN card_recurring_purchases occurrence ON occurrence.purchase_id=p.id
                        LEFT JOIN card_recurring_series series ON series.id=occurrence.series_id
                        LEFT JOIN card_fixed_instances fixed ON fixed.purchase_id=p.id '''
                    installment=f"""CASE WHEN fixed.number IS NOT NULL THEN 'Fixa ' || fixed.number || '/∞'
                        WHEN occurrence.number IS NOT NULL THEN 'Fixa ' || occurrence.number || '/' || series.count
                        ELSE {installment} END"""
                match_purchase = f'''purchase_matches(COALESCE(e.realized_day,e.expected_day),e.description || ' ' || COALESCE((
                        SELECT COALESCE(parent.name || ' / ','') || c.name FROM categories c
                        LEFT JOIN categories parent ON parent.id=c.parent_id WHERE c.id=e.category_id
                    ),'Sem categoria') || ' ' || COALESCE(x.reason,''),CASE WHEN x.reason IS NULL
                    THEN purchase_state(e.state) ELSE 'Cancelada' END,{installment},-e.cents)'''
                filters = f''' AND ({match_purchase}
                    OR EXISTS (
                        SELECT 1 FROM card_refunds f JOIN reversals r ON r.id=f.reversal_id
                        LEFT JOIN reversal_cancellations rx ON rx.reversal_id=r.id
                        WHERE f.purchase_id=p.id AND {credit_match}
                    )
                )'''
            cursor_filter = ' AND p.id<?' if before is not None else ''
            parameters = (card_id,before) if before is not None else (card_id,)
            rows = db.execute('''SELECT p.id,'''+CardSchedule.count_sql(db)+''',e.expected_day,e.realized_day,e.description,e.cents,e.state,e.revision,x.reason,e.category_id,
                '''+match_purchase+'''
                FROM card_purchases p JOIN lifecycle_entries e ON e.id=p.entry_id
                LEFT JOIN card_plan_cancellations x ON x.purchase_id=p.id '''+joins+'''
                WHERE p.card_id=? AND (e.deleted=0 OR x.purchase_id IS NOT NULL)
                ''' + cursor_filter + filters + ' ORDER BY p.id DESC LIMIT 51', parameters).fetchall()
            ids = [row[0] for row in rows[:50] if row[-1]]
            displayed_ids=[row[0] for row in rows[:50]]
            imported_parts = CardImportParts.labels(db, ids)
            credits = {identity: [] for identity in displayed_ids}
            if displayed_ids:
                marks = ','.join('?' for _ in displayed_ids)
                credit_join,credit_filter = '', ''
                if filtered:
                    credit_join = ''' JOIN card_purchases purchase ON purchase.id=f.purchase_id
                        JOIN lifecycle_entries e ON e.id=purchase.entry_id '''
                    credit_filter = ' AND '+credit_match
                query = '''SELECT purchase_id,day,cents,reason,cancellation_reason FROM (
                    SELECT f.purchase_id,r.day,r.cents,r.reason,rx.reason AS cancellation_reason,
                           ROW_NUMBER() OVER (PARTITION BY f.purchase_id ORDER BY r.id DESC) AS pos
                    FROM card_refunds f JOIN reversals r ON r.id=f.reversal_id
                    LEFT JOIN reversal_cancellations rx ON rx.reversal_id=r.id
                    ''' + credit_join + ' WHERE f.purchase_id IN (' + marks + ')' + credit_filter + '''
                    ) WHERE pos<=21 ORDER BY purchase_id,pos'''
                for pid,day,cents,reason,cancelled in db.execute(query, displayed_ids):
                    credits[pid].append(dict(day=day,cents=cents,reason=reason,cancellation_reason=cancelled))
            from card_terms import CardTerms
            terms=CardTerms.all(db,ids)
            recurrence={}
            if ids:
                marks=','.join('?' for _ in ids)
                for pid,n,total in db.execute('SELECT x.purchase_id,x.number,s.count FROM card_recurring_purchases x JOIN card_recurring_series s ON s.id=x.series_id WHERE x.purchase_id IN ('+marks+')',ids):
                    recurrence[pid]=dict(occurrence_number=n,occurrence_total=total)
                for pid,sid,n in db.execute('SELECT purchase_id,series_id,number FROM card_fixed_instances WHERE purchase_id IN ('+marks+')',ids):
                    recurrence[pid]=dict(fixed_series_id=sid,occurrence_number=n,occurrence_total=None)
            history = []
            for pid,count,expected,realized,description,cents,state,revision,reason,category,matches in rows[:50]:
                term = terms.get(pid,{})
                record = dict(**recurrence.get(pid,{}),id=pid,installments=term.get('installment_total',count),
                              first_installment=term.get('first_installment',1),
                              entry=dict(expected_day=expected,realized_day=realized,description=description,
                                         cents=cents,label='Cancelada' if reason else EntryLifecycle.LABELS[state],
                                         revision=revision,cancellation_reason=reason,category_id=category),
                              credits=credits[pid][:20],credits_truncated=len(credits[pid])>20)
                if not matches:
                    record['credit_only']=True
                if record['installments']==1 and pid in imported_parts:
                    number,total,_=imported_parts[pid]
                    record['imported_part']=dict(number=number,total=total)
                history.append(record)
            return dict(rows=history, next_before=rows[49][0] if len(rows)>50 else None)

    def card_export(self, token, workspace, card_id, *, format="xlsx", layout="detail", month=None):
        with self.finance.connection(token, workspace) as db:
            try:
                return CardPurchaseExport.document(db, card_id, format=format, layout=layout, month=month)
            except ValueError as error:
                raise StatementFilterError(str(error)) from error

    def card_payments(self, token, workspace, card_id, before=None, *, origin_query='', invoice_query='', amount_query=''):
        from card_payments import CardPayments
        from card_statement import CardStatement
        origin_query = CardStatement.search_text(CardStatement.date_query(origin_query))
        invoice_query = CardStatement.search_text(CardStatement.date_query(invoice_query))
        amount_query = CardStatement.money_query(amount_query)
        def matches(origin, invoice, cents, account, reason):
            origin_label = origin[8:10]+'/'+origin[5:7]+'/'+origin[:4]
            invoice_label = invoice[8:10]+'/'+invoice[5:7]+'/'+invoice[:4] if invoice else 'Saldo anterior'
            invoice_label += ' Cancelado · '+reason if reason else ''
            return (origin_query in CardStatement.search_text(origin_label+' '+account)
                    and invoice_query in CardStatement.search_text(invoice_label)
                    and amount_query in CardStatement.money_search(cents))
        with self.finance.connection(token, workspace) as db:
            if card_id > 2**63-1 or not db.execute('SELECT 1 FROM cards WHERE id=?', (card_id,)).fetchone():
                raise StatementFilterError('Cartão não encontrado.')
            condition = ''
            if origin_query or invoice_query or amount_query:
                db.create_function('payment_matches',5,matches,deterministic=True)
                condition = ' AND payment_matches(p.day,p.invoice_due,p.cents,a.name,x.reason)'
            rows = db.execute('''SELECT p.id,p.day,p.invoice_due,p.cents,a.name,x.reason,
                    e.state,e.reconciled_day,e.reason,d.previous_state,d.reconciled_day,d.reason
                FROM card_payments p JOIN transfers t ON t.id=p.transfer_id
                JOIN accounts a ON a.id=t.source_id JOIN lifecycle_entries e ON e.id=p.entry_id
                LEFT JOIN card_payment_cancellations x ON x.payment_id=p.id
                LEFT JOIN card_payment_source_debits d ON d.payment_id=p.id
                WHERE p.card_id=? AND (? IS NULL OR p.id<?)''' + condition + ' ORDER BY p.id DESC LIMIT 51',
                (card_id,before,before)).fetchall()
            return dict(rows=[dict(card_payment_id=pid, day=day, due=due, cents=cents, account=account,
                                   reason=reason, can_cancel=reason is None and CardPayments.reversible_proof(proof))
                              for pid,day,due,cents,account,reason,*proof in rows[:50]],
                        next_before=rows[49][0] if len(rows)>50 else None)

    def card_purchase_credits(self, token, workspace, purchase_id, before=None):
        with self.finance.bound(token, workspace) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'read-card-purchase-credits')
            try:
                purchase = CardPurchases(accounts).get(purchase_id)
            except ValueError as error:
                raise StatementFilterError(str(error)) from error
            if purchase['entry']['deleted'] or not purchase['entry']['realized']:
                raise StatementFilterError('Selecione uma compra realizada ativa.')
            rows = db.execute('''SELECT r.id,r.day,r.cents,r.reason,x.reason
                FROM card_refunds f JOIN reversals r ON r.id=f.reversal_id
                LEFT JOIN reversal_cancellations x ON x.reversal_id=r.id
                WHERE f.purchase_id=? AND (? IS NULL OR r.id<?) ORDER BY r.id DESC LIMIT 51''',
                (purchase_id,before,before)).fetchall()
            return dict(first_due=purchase['allocations'][0]['due'] if purchase['allocations'] else None,
                        rows=[dict(reversal_id=rid,day=day,cents=cents,reason=reason,cancellation_reason=canceled)
                              for rid,day,cents,reason,canceled in rows[:50]],
                        next_before=rows[49][0] if len(rows)>50 else None)

    def budget(self, token, workspace, month):
        with self.finance.bound(token, workspace) as (db, context):
            try:
                accounts = BoundAccounts(db, context.user_id, 'read-budget')
                report = accounts.budgets.report(month)
                from recurrence_settings import budget_scheduled
                return budget_scheduled(db, accounts.recurrences, report, month)
            except ValueError as error:
                raise StatementFilterError(str(error)) from error

    def budget_schedule(self, token, workspace, year, category, kind=None):
        with self.finance.bound(token, workspace) as (db, context):
            return BoundAccounts(db, context.user_id, 'read-budget-schedule').budgets.schedule(year,category,kind)

    def budget_details(self, token, workspace, month, **filters):
        with self.finance.bound(token, workspace) as (db, context):
            try:
                return BoundAccounts(db, context.user_id, 'read-budget').budgets.details(month, **filters)
            except ValueError as error:
                raise StatementFilterError(str(error)) from error

    def occurrence(self, token, workspace, kind, series_id, number):
        with self.finance.bound(token, workspace) as (db, context):
            accounts = BoundAccounts(db, context.user_id, 'read-occurrence')
            try:
                item = accounts.occurrence_lifecycle.peek(kind, series_id, number)
            except ValueError as error:
                raise StatementFilterError(str(error)) from error
            if not BetaWrites.editable_occurrence(db, item):
                raise StatementFilterError('Esta ocorrência já não está disponível para edição.')
            return item

    def catalog(self, token, workspace, resource):
        with self.finance.connection(token, workspace) as db:
            accounts = SimpleNamespace(connect=lambda: nullcontext(db))
            if resource == 'categories':
                return Accounts.categories(accounts)
            services = {'account-types': AccountTypes, 'contacts': Contacts, 'payment-methods': PaymentMethods}
            return services[resource](accounts).list()

    def plans(self, token, workspace):
        with self.finance.bound(token, workspace) as (db, context):
            return EntryLifecycle(BoundAccounts(db, context.user_id, 'plans')).plans()

    def deleted(self, token, workspace):
        with self.finance.bound(token, workspace) as (db, context):
            has_card_moves = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_entry_moves'").fetchone()
            exclude_card_moves = (
                'AND NOT EXISTS(SELECT 1 FROM card_entry_moves c WHERE c.entry_id=e.id)'
                if has_card_moves else ''
            )
            rows = db.execute('''SELECT e.id,e.revision,e.kind,e.description,e.cents,
                    COALESCE(e.realized_day,e.expected_day),a.name,e.realized_day IS NOT NULL
                FROM lifecycle_entries e JOIN accounts a ON a.id=e.account_id
                LEFT JOIN movements m ON m.id=e.movement_id LEFT JOIN transfers t ON t.id=e.transfer_id
                WHERE e.deleted=1 AND e.state IN (0,1,2)

                  AND NOT EXISTS(SELECT 1 FROM reversals r WHERE m.id IN (r.movement_id,r.original_movement_id)
                       OR t.id IN (r.transfer_id,r.original_transfer_id))
                  AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))
                ''' + exclude_card_moves + '''
                ORDER BY e.id DESC LIMIT 201''').fetchall()
            keys = ('id','revision','kind','description','cents','day','account','realized')
            return {'rows':[dict(zip(keys,row)) for row in rows[:200]], 'truncated':len(rows)>200}

    def export(self, token, workspace, month, **filters):
        return self.statement(token, workspace, month, **filters, export=True)

    def excel(self, token, workspace, month, **filters):
        document = self.statement(token, workspace, month, **filters, export=True, spreadsheet=True)
        return dict(document, content=b64encode(document['content']).decode('ascii'), encoding='base64')

    def statement(self, token, workspace, month, account_id=None, category=None, order='desc', include_planned=False, *,
                  export=False, spreadsheet=False, layout='detail', report_rows=False, description=None, column_date=None,
                  column_account=None, column_status=None, column_category=None, column_amount=None,
                  column_balance=None, column_contact=None):
        from card_statement import CardStatement
        if order not in ('asc', 'desc'):
            raise StatementFilterError('Ordenação inválida.')
        direction = 'ASC' if order == 'asc' else 'DESC'
        first = date.fromisoformat(month + '-01')
        following = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        start, end = first.isoformat(), following.isoformat()
        limit = 10000 if export or report_rows else 200
        column_queries = {name: MovementSearch.filter_text(value) for name, value in (
            ('description', description), ('column_date', CardStatement.date_query(column_date or '')),
            ('column_account', column_account), ('column_status', column_status),
            ('column_category', column_category), ('column_contact', column_contact),
            ('column_amount', CardStatement.money_query(column_amount or '')),
            ('column_balance', CardStatement.money_query(column_balance or '')),
        ) if value}

        category_labels = {}
        contact_labels = {}
        all_balances = {}
        projected_days = {}
        today = today_in_sao_paulo().isoformat()

        def matches_columns(day, description_text, account, state, category_id, cents, realized_id, contact_id):
            displays = {
                'description': description_text or '',
                'column_account': account or '',
                'column_status': state or '',
                'column_category': category_labels.get(category_id, '—'),
                'column_contact': contact_labels.get(contact_id, '—'),
            }
            if 'column_status' in column_queries and state in ('Previsto', 'Confirmado · previsto') and day and day < today:
                displays['column_status'] += ' · vencido'
            if 'column_date' in column_queries:
                displays['column_date'] = '/'.join(reversed(day.split('-'))) if day else ''
            if 'column_amount' in column_queries:
                displays['column_amount'] = CardStatement.money_search(cents)
            if 'column_balance' in column_queries:
                balance = projected_days.get(day) if include_planned else all_balances.get(realized_id)
                displays['column_balance'] = CardStatement.money_search(balance)
            return all(query in MovementSearch.filter_text(displays[name]) for name, query in column_queries.items())

        params = {'start': start, 'end': end, 'account_id': account_id, 'category': category, 'limit':limit + 1}
        with self.finance.bound(token, workspace) as (db, context):
            if column_category:
                category_labels = {row['id']: row['label'] for row in Accounts.categories(
                    SimpleNamespace(connect=lambda: nullcontext(db)))}
            if column_contact:
                contact_labels = dict(db.execute('SELECT id,name FROM contacts'))
            if column_queries:
                db.create_function('statement_matches_columns', 8, matches_columns)
            if account_id is not None and db.execute('SELECT 1 FROM cards WHERE account_id=?', (account_id,)).fetchone():
                raise StatementFilterError('Consulte a conta do cartão em Cartões de crédito.')
            if isinstance(category, int) and not db.execute('SELECT 1 FROM categories WHERE id=?', (category,)).fetchone():
                raise StatementFilterError('Categoria não encontrada.')
            recurring = self._recurring_rows(db, context.user_id, month, account_id)
            recurring.extend(self._invoice_forecasts(db, start, end, account_id))
            summary = self._statement_summary(db, start, end, account_id) if not export or column_balance else None
            if include_planned and (not export or column_balance):
                projected_days = self._projected_days(db, params, summary['previous'], recurring)
            elif column_balance:
                all_balances = self._running_balances(db, start, end, account_id, summary['previous'], None)
            totals = ''
            visible_totals = ''
            if category is not None and not export:
                totals = ''', COUNT(CASE WHEN planned=0 THEN 1 END) OVER () AS matched_count,
                             SUM(CASE WHEN planned=0 THEN cents ELSE 0 END) OVER () AS matched_net'''
                visible_totals = ',v.matched_count,v.matched_net'
            rows = db.execute('''WITH entries(id,day,description,cents,account,state,planned,category_id,is_transfer,account_id,entry_id,contact_id) AS (
                SELECT m.id,m.day,m.description,m.cents,a.name,
                       CASE WHEN e.state=3 THEN 'Conciliado' ELSE 'Confirmado' END,0,
                       CASE WHEN r.id IS NULL THEN m.category_id ELSE r.category_id END,m.transfer_id IS NOT NULL,
                       m.account_id, e.id, m.contact_id
                FROM movements m JOIN accounts a ON a.id=m.account_id
                LEFT JOIN reversals r ON r.movement_id=m.id
                LEFT JOIN lifecycle_entries e ON e.movement_id=m.id OR e.transfer_id=m.transfer_id
                WHERE m.day>=:start AND m.day<:end AND m.deleted=0
                      AND (:account_id IS NULL OR m.account_id=:account_id)
                      AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
                UNION ALL
                SELECT e.id,e.expected_day,e.description,
                       CASE WHEN e.kind='income' THEN e.cents ELSE -e.cents END,a.name,
                       CASE WHEN e.state=2 THEN 'Confirmado · previsto' ELSE 'Previsto' END,1,
                       e.category_id,e.kind='transfer',e.account_id,e.id,e.contact_id
                FROM lifecycle_entries e JOIN accounts a ON a.id=e.account_id
                WHERE e.expected_day>=:start AND e.expected_day<:end AND e.state IN (1,2)
                      AND (:account_id IS NULL OR e.account_id=:account_id)
                      AND e.realized_day IS NULL AND e.deleted=0
                      AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))
                      AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
                UNION ALL
                SELECT e.id,e.expected_day,e.description,e.cents,a.name,
                       CASE WHEN e.state=2 THEN 'Confirmado · previsto' ELSE 'Previsto' END,1,
                       NULL,1,e.destination_id,e.id,NULL
                FROM lifecycle_entries e JOIN accounts a ON a.id=e.destination_id
                WHERE e.expected_day>=:start AND e.expected_day<:end AND e.state IN (1,2)
                      AND e.kind='transfer' AND e.realized_day IS NULL AND e.deleted=0
                      AND (:account_id IS NULL OR e.destination_id=:account_id)
                      AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))
                      AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
                ), visible AS (
                SELECT id,day,description,cents,account,state,planned,account_id,entry_id,is_transfer,category_id,contact_id''' + totals + '''
                FROM entries
                WHERE (:category IS NULL OR (NOT is_transfer AND (
                    (:category='none' AND category_id IS NULL) OR
                    category_id IN (SELECT id FROM categories WHERE id=:category OR parent_id=:category))))
                ''' + ("AND statement_matches_columns(day, description, account, state, category_id, cents, CASE WHEN planned=0 THEN id END, contact_id)" if column_queries else "") + '''
                ORDER BY day ''' + direction + ''',planned,id ''' + direction + ''' LIMIT :limit
                )
                SELECT v.id,v.day,v.description,v.cents,v.account,v.state,v.account_id,
                       CASE WHEN (''' + BetaWrites.EDITABLE_ENTRY + ''') OR (''' + BetaWrites.EDITABLE_TRANSFER + ''') THEN e.id END,e.revision,
                       v.category_id,
                       v.contact_id,
                       CASE WHEN e.movement_id IS NULL THEN e.payment_method_id ELSE m.payment_method_id END,
                       v.is_transfer, COALESCE(t.source_id,e.account_id), COALESCE(t.destination_id,e.destination_id),
                       CASE WHEN v.state='Confirmado' AND NOT EXISTS(SELECT 1 FROM reversals r
                            WHERE m.id IN (r.movement_id,r.original_movement_id)
                               OR t.id IN (r.transfer_id,r.original_transfer_id))
                            THEN COALESCE(m.recurrence_id,t.transfer_recurrence_id) END,
                       COALESCE(t.occurrence_number,m.occurrence_number),
                       cp.id,
                       CASE WHEN t.transfer_recurrence_id IS NOT NULL
                            THEN (SELECT count FROM transfer_recurrences WHERE id=t.transfer_recurrence_id)
                            ELSE (SELECT count FROM recurrences WHERE id=m.recurrence_id) END,
                       CASE WHEN m.id IS NOT NULL AND e.state IN (2,3)
                            THEN e.id END,
                       CASE WHEN v.planned=0 AND cp.id IS NULL AND m.id IS NOT NULL
                            THEN CASE WHEN t.id IS NULL THEN 'm:'||m.id ELSE 't:'||t.id END END,
                       (SELECT r.id FROM reversals r WHERE r.movement_id=m.id OR r.transfer_id=t.id),
                       e.expected_day,t.id AS transfer_id,
                       CASE WHEN e.state=3 AND e.deleted=0 AND cp.id IS NULL
                            AND (''' + BetaWrites.DELETABLE_ORIGIN + ''') THEN e.id END''' + visible_totals + '''
                FROM visible v
                LEFT JOIN lifecycle_entries e ON e.id=v.entry_id
                LEFT JOIN movements m ON v.planned=0 AND m.id=v.id
                LEFT JOIN transfers t ON t.id=COALESCE(e.transfer_id,m.transfer_id)
                LEFT JOIN card_payments cp ON cp.transfer_id=t.id
                ORDER BY v.day ''' + direction + ''',v.planned,v.id ''' + direction, params).fetchall()
            if export:
                categories = {row['id']:row for row in Accounts.categories(SimpleNamespace(connect=lambda: nullcontext(db)))}
                if layout=='spreadsheet':
                    account_names=dict(db.execute('SELECT id,name FROM accounts'))
                    contact_names=dict(db.execute('SELECT id,name FROM contacts'))
                    method_names=dict(db.execute('SELECT id,name FROM payment_methods'))
            else:
                forecast_net = self._planned_net(db, params) + sum(item['cents'] for item in recurring)
                if not include_planned:
                    wanted = [row[0] for row in rows if row[5] in ('Confirmado', 'Conciliado')]
                    balances = all_balances if column_balance else self._running_balances(
                        db, start, end, account_id, summary['previous'], wanted)
            if category is None:
                projected = recurring
            else:
                selected = {None} if category == 'none' else {category}
                if isinstance(category, int):
                    selected.update(row[0] for row in db.execute('SELECT id FROM categories WHERE parent_id=?', (category,)))
                projected = [item for item in recurring if not item['is_transfer'] and item['category_id'] in selected]
            if not export:
                from investment_entry_lock import locks as investment_locks
                investment = investment_locks(db, {value for row in rows for value in (row[7], row[19], row[24])})
                from investment_nicknames import by_asset as investment_nicknames  # 1.0089 r7
                nicknames = investment_nicknames(db, {lock['asset'] for lock in investment.values() if lock.get('asset')})
            else:
                investment = {}
                nicknames = {}
        fields = ('id', 'day', 'description', 'cents', 'account', 'state', 'account_id', 'entry_id', 'revision',
                  'category_id', 'contact_id', 'payment_method_id', 'is_transfer', 'source_id', 'destination_id')
        merged = []
        for row in rows:
            item = dict(zip(fields, row))
            if not export and not include_planned and item['state'] in ('Confirmado', 'Conciliado'):
                item['balance'] = balances.get(item['id'])
            series_id, occurrence_number, payment_id, recurrence_total = row[len(fields):len(fields) + 4]
            if occurrence_number is not None and recurrence_total is not None:
                item['recurrence_index'] = {'number': occurrence_number, 'total': recurrence_total}
            if payment_id is not None and (export or item['state']=='Confirmado'):
                item['card_payment_id'] = payment_id
            item['bulk_entry_id'] = row[len(fields)+4]
            item['reversal_reference'], item['reversal_id'] = row[len(fields)+5:len(fields)+7]
            item['expected_day'], item['transfer_id'] = row[len(fields)+7:len(fields)+9]
            if row[len(fields)+9] is not None:
                item['deletable_entry_id'] = row[len(fields)+9]
            lock = next((investment[value] for value in (item['entry_id'], item['bulk_entry_id'], item.get('deletable_entry_id'))
                         if value in investment), None)
            if lock:
                item['investment_lock'] = lock
                if lock.get('asset') in nicknames:
                    from investment_nicknames import shorten
                    shorten(item, *nicknames[lock['asset']])
            if series_id is not None and occurrence_number is not None:
                kind = 'transfer' if item['is_transfer'] else 'expense' if item['cents'] < 0 else 'income'
                item['occurrence'] = dict(kind=kind, id=series_id, number=occurrence_number)
            merged.append(item)
        merged.extend(item for item in projected if not column_queries or matches_columns(
            item['day'], item['description'], item['account'], item['state'], item.get('category_id'), item['cents'], None,
            item.get('contact_id')))
        merged.sort(key=lambda item: item['day'], reverse=order == 'desc')
        if export:
            if len(merged) > limit:
                raise StatementFilterError('O extrato excede 10.000 linhas. Selecione uma conta ou categoria.')
            if layout=='spreadsheet':
                from spreadsheet_export import SpreadsheetExport
                return SpreadsheetExport.statement(month,merged,categories,account_names,contact_names,method_names,spreadsheet=spreadsheet)
            return StatementExport.monthly(month, merged, categories, spreadsheet=spreadsheet)
        if include_planned:
            for item in merged:
                item['balance'] = projected_days.get(item['day'])
        previous_covered = summary.pop('previous_covered')
        if report_rows and len(merged)>limit:
            raise StatementFilterError('Mais de 10.000 lançamentos nesta competência. Selecione uma conta.')
        result = {'rows': merged[:limit], 'truncated': len(merged) > limit, 'summary': summary,
                  'previous_covered': previous_covered,
                  'projection': {'net': forecast_net,
                                 'final': None if summary['final'] is None else summary['final'] + forecast_net}}
        if category is not None:
            result.update(category_filtered=True, matched_count=rows[0][-2] if rows else 0,
                          matched_net=rows[0][-1] if rows else 0)
        return result

    @staticmethod
    def _projected_days(db, params, previous, recurring):
        if previous is None:
            return {}
        events = db.execute('''SELECT day,SUM(cents) FROM (
            SELECT m.day,m.cents FROM movements m
            WHERE m.deleted=0 AND m.day>=:start AND m.day<:end
              AND (:account_id IS NULL OR m.account_id=:account_id)
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
            UNION ALL
            SELECT a.initial_day,a.cents FROM accounts a
            WHERE a.initial_day>=:start AND a.initial_day<:end
              AND (:account_id IS NULL OR a.id=:account_id)
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)
            UNION ALL
            SELECT e.expected_day,CASE WHEN e.kind='transfer' THEN CASE
                WHEN :account_id=e.account_id THEN -e.cents
                WHEN :account_id=e.destination_id THEN e.cents ELSE 0 END
                WHEN e.kind='expense' THEN -e.cents ELSE e.cents END
            FROM lifecycle_entries e WHERE e.expected_day>=:start AND e.expected_day<:end
              AND e.state IN (1,2) AND e.realized_day IS NULL AND e.deleted=0
              AND (:account_id IS NULL OR :account_id IN (e.account_id,e.destination_id))
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN(e.account_id,e.destination_id))
              AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
        ) GROUP BY day''', params).fetchall()
        totals=dict(events)
        for item in recurring:
            totals[item['day']]=totals.get(item['day'],0)+item['cents']
        result={};balance=previous
        for day in sorted(totals):
            balance+=totals[day];result[day]=balance
        return result

    @staticmethod
    def _planned_net(db, params):
        return db.execute('''SELECT COALESCE(SUM(CASE
                WHEN e.kind='transfer' THEN CASE
                    WHEN :account_id=e.account_id THEN -e.cents
                    WHEN :account_id=e.destination_id THEN e.cents ELSE 0 END
                WHEN e.kind='expense' THEN -e.cents ELSE e.cents END),0)
            FROM lifecycle_entries e WHERE e.expected_day>=:start AND e.expected_day<:end
                AND e.state IN (1,2) AND e.realized_day IS NULL AND e.deleted=0
                AND (:account_id IS NULL OR :account_id IN (e.account_id,e.destination_id))
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))
                AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)''', params).fetchone()[0]

    @staticmethod
    def _invoice_forecasts(db, start, end, account_id):
        from card_payments import CardPayments
        result = []
        query = '''SELECT c.id,CASE WHEN u.card_id IS NULL THEN c.payment_account_id END,a.name FROM cards c
            JOIN accounts a ON a.id=c.account_id
            LEFT JOIN card_payment_account_opt_out u ON u.card_id=c.id'''
        params = ()
        if account_id is not None:
            query += ''' WHERE (c.payment_account_id=? AND u.card_id IS NULL) OR EXISTS(
                SELECT 1 FROM card_payment_plans p
                WHERE p.card_id=c.id AND p.payment_id IS NULL AND p.source_id=?
                  AND p.day>=? AND p.day<?)'''
            params = (account_id, account_id, start, end)
        cards = db.execute(query, params).fetchall()
        names = dict(db.execute('SELECT id,name FROM accounts'))
        for identity, default_source, name in cards:
            for day, bank_id, amount, scheduled, invoice_due in CardPayments.forecast_parts(db,identity,start,end,default_source):
                if account_id is not None and account_id != bank_id:
                    continue
                label = 'Pagamento previsto' if scheduled else 'Projeção de fatura'
                result.append(dict(id=-identity,day=day,description=label+' · '+name,
                                   cents=-amount,account=names[bank_id],account_id=bank_id,state=label,
                                   entry_id=None,is_transfer=True,projected_invoice=True,card_id=identity,
                                   invoice_due=invoice_due))
        return result

    @staticmethod
    def _recurring_rows(db, actor, month, account_id):
        rows = []
        accounts = BoundAccounts(db, actor, 'statement')
        card_accounts = {row[0] for row in db.execute('SELECT account_id FROM cards')}
        if db.execute('SELECT 1 FROM recurrences WHERE active=1 LIMIT 1').fetchone():
            for item in accounts.recurrences.scheduled(month, pending_only=True):
                if item['account_id'] in card_accounts or account_id is not None and item['account_id'] != account_id:
                    continue
                if item.get('show_in_statement') is False:
                    continue  # 1.0088 r37: série só no Orçamento e nas Metas.
                cents = -item['cents'] if item['kind'] == 'expense' else item['cents']
                label = 'Confirmado · previsto' if item['state']==2 else item['label']
                rows.append(dict(id=item['id'], day=item['due'], description=item['description'], cents=cents,
                                 account=item['account'], account_id=item['account_id'], state=label,
                                 entry_id=None, is_transfer=False, category_id=item['category_id'],
                                 contact_id=item['contact_id'],payment_method_id=item['payment_method_id'],
                                 revision=item.get('revision', 0),
                                 occurrence=BetaQueries._occurrence_reference(item, item['kind']),
                                 recurrence_index={'number':item['number'], 'total':item['count']} if item['count'] is not None else None,
                                 variable_amount=item.get('variable_amount', False),series_cents=item.get('series_cents'),average_samples=item.get('average_samples')))
        if db.execute('SELECT 1 FROM transfer_recurrences WHERE active=1 LIMIT 1').fetchone():
            for item in accounts.transfer_recurrences.scheduled(month, pending_only=True):
                if item['source_id'] in card_accounts or item['destination_id'] in card_accounts:
                    continue
                for identity, name, cents in ((item['source_id'], item['source'], -item['cents']),
                                              (item['destination_id'], item['destination'], item['cents'])):
                    if account_id is None or identity == account_id:
                        label = 'Confirmado · previsto' if item['state']==2 else item['label']
                        rows.append(dict(id=item['id'], day=item['due'], description=item['description'], cents=cents,
                                         account=name, account_id=identity, state=label, entry_id=None,
                                         source_id=item['source_id'],destination_id=item['destination_id'],
                                         payment_method_id=item['payment_method_id'],
                                         is_transfer=True, revision=item.get('revision', 0),
                                         occurrence=BetaQueries._occurrence_reference(item, 'transfer'),
                                         occurrence_number=item['number'],
                                         recurrence_index={'number':item['number'], 'total':item['count']} if item['count'] is not None else None))
        return rows

    @staticmethod
    def _occurrence_reference(item, kind):
        return {'kind': kind, 'id': item['id'], 'number': item['number']} if item['state'] in (1,2) else None

    @staticmethod
    def _running_balances(db, start, end, account_id, previous, wanted):
        if previous is None or wanted == []:
            return {}
        params = {'start':start, 'end':end, 'account_id':account_id, 'previous':previous,
                  'wanted':json.dumps(wanted) if wanted is not None else None}
        rows = db.execute('''WITH events(day,priority,sort_id,movement_id,cents) AS (
            SELECT m.day,1,m.id,m.id,m.cents FROM movements m
            WHERE m.deleted=0 AND m.day>=:start AND m.day<:end
              AND (:account_id IS NULL OR m.account_id=:account_id)
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
            UNION ALL
            SELECT a.initial_day,0,a.id,NULL,a.cents FROM accounts a
            WHERE a.initial_day>=:start AND a.initial_day<:end
              AND (:account_id IS NULL OR a.id=:account_id)
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)
        ), running AS (
            SELECT movement_id,:previous+SUM(cents) OVER (
                ORDER BY day,priority,sort_id ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS balance
            FROM events
        ) SELECT movement_id,balance FROM running WHERE movement_id IS NOT NULL
          AND (:wanted IS NULL OR movement_id IN (SELECT value FROM json_each(:wanted)))''', params)
        return dict(rows)

    @staticmethod
    def _statement_summary(db, start, end, account_id=None):
        # Keep prior history in the database. The 200-row display limit does
        # not affect balances or totals, and planned entries never enter them.
        params = {'start': start, 'end': end, 'account_id': account_id}
        opening_before, initial, pending, covered = db.execute('''SELECT
            COALESCE(SUM(CASE WHEN initial_day < :start THEN cents END), 0),
            COALESCE(SUM(CASE WHEN initial_day >= :start AND initial_day < :end THEN cents END), 0),
            COALESCE(MAX(initial_day IS NULL OR initial_day=''), 0),
            COUNT(CASE WHEN initial_day < :start THEN 1 END)
            FROM accounts a WHERE (:account_id IS NULL OR a.id=:account_id)
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)''', params).fetchone()
        prior, income, expense, transfer_in, transfer_out = db.execute('''SELECT
            COALESCE(SUM(CASE WHEN day < :start THEN cents END), 0),
            COALESCE(SUM(CASE WHEN day >= :start AND transfer_id IS NULL AND cents > 0 THEN cents END), 0),
            COALESCE(SUM(CASE WHEN day >= :start AND transfer_id IS NULL AND cents < 0 THEN -cents END), 0),
            COALESCE(SUM(CASE WHEN day >= :start AND transfer_id IS NOT NULL AND cents > 0 THEN cents END), 0),
            COALESCE(SUM(CASE WHEN day >= :start AND transfer_id IS NOT NULL AND cents < 0 THEN -cents END), 0)
            FROM movements WHERE deleted=0 AND day < :end
                AND (:account_id IS NULL OR account_id=:account_id)
                AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=movements.account_id)''', params).fetchone()
        previous = opening_before + prior
        return dict(previous=None if pending else previous, previous_covered=bool(covered),
                    initial=initial, income=income, expense=expense,
                    transfer_in=transfer_in, transfer_out=transfer_out,
                    final=None if pending else previous + initial + income - expense + transfer_in - transfer_out)


def build_beta(root, store, identity_key, envelopes, wrap, *, limit, canonical_host='terakron.com.br', pages=False, mailer=None, public_index=False, investments_enabled=False, session_idle_seconds=None):
    spaces = root / 'workspaces'
    spaces.mkdir(mode=0o700, exist_ok=True)
    identity_path = root / 'identity.sqlite3'
    if identity_path.is_symlink() or identity_path.is_junction():
        raise ValueError('Identidade indisponível.')
    identity = BetaIdentity(store, identity_path, identity_key, idle_seconds=session_idle_seconds)
    with identity.transaction() as auth_db:
        if envelopes.retired_workspaces is not None:
            envelopes.retired_workspaces.require_clean_identity(auth_db)
            from account_retirement import remove_closed_workspace
            for closed in envelopes.retired_workspaces.read():
                remove_closed_workspace(spaces,closed)
        existing = [row[0] for row in auth_db.execute("SELECT workspace FROM beta_registrations WHERE state='ready'")]
    bootstrap = BootstrapKeys()
    database_backend.configure(ConnectionRegistry(store, bootstrap))

    def initialize(path):
        Accounts(path, enable_cards=True)
        with closing(database_backend.connect(path)) as db, db:
            BetaWrites.install(db)

    storage = WorkspaceStorage(spaces, store, EncryptedBackups(store), envelopes, wrap, initialize, bootstrap)
    # Existing workspaces must receive the same schema as newly registered ones.
    # Run once at trusted startup, before serving requests, with encrypted backup.
    for workspace in existing:
        TenantPolicy.workspace(workspace)
        folder = spaces / workspace
        path = folder / 'financeiro.sqlite3'
        if folder.is_symlink() or folder.is_junction() or path.is_symlink() or path.is_junction() or folder.resolve(strict=True).parent != spaces.resolve(strict=True):
            raise RuntimeError('Caminho de migração inválido.')
        key = envelopes.open(storage.get((workspace,'finance')),workspace,'finance')
        with closing(store.connect(path,key,readonly=True)) as db:
            version = db.execute('SELECT version FROM card_schema WHERE id=1').fetchone()[0]
            columns = {row[1] for row in db.execute('PRAGMA table_info(payment_methods)')}
            has_category_merges = db.execute("SELECT 1 FROM sqlite_master WHERE name='category_merges' AND type='table'").fetchone()
            has_category_deletions = db.execute("SELECT 1 FROM sqlite_master WHERE name='category_deletions' AND type='table'").fetchone()
            has_budget_defaults = db.execute("SELECT 1 FROM sqlite_master WHERE name='budget_defaults' AND type='table'").fetchone()
            has_budget_schedules = db.execute("SELECT 1 FROM sqlite_master WHERE name='budget_schedules' AND type='table'").fetchone()
            has_budget_audit = db.execute("""SELECT COUNT(*) FROM sqlite_master
                WHERE type='trigger' AND tbl_name IN ('budget_defaults','budget_schedules')
                AND name LIKE 'audit_budget_%'""").fetchone()[0] == 6
            has_payment_plan_audit = AuditTrail.installed(db,'card_payment_plans')
            has_notes = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_notes'").fetchone()
            has_note_audit = not has_notes or AuditTrail.installed(db,'investment_notes')
            has_note_cash_index = db.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='beta_note_cash_match'").fetchone()
            has_note_settlements = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_note_settlements'").fetchone()
            has_settlement_audit = not has_note_settlements or AuditTrail.installed(db,'investment_note_settlements')
            has_payment_source_debits = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_payment_source_debits'").fetchone()
            has_payment_opt_out = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_payment_account_opt_out'").fetchone()
            has_entry_templates = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='entry_templates'").fetchone()
            has_account_institutions = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='account_institutions'").fetchone()
            has_category_scopes=AuditTrail.installed(db,'category_scopes')
            has_budget_natures=AuditTrail.installed(db,'budget_nature_targets')
            needs_migration = (version < Cards.SCHEMA_VERSION or 'archived' not in columns
                               or not has_category_merges or not has_category_deletions or not has_budget_defaults or not has_budget_schedules
                               or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archived_account_types'").fetchone()
                               or not has_budget_audit or not has_payment_plan_audit or not has_note_audit or not has_settlement_audit
                               or not has_note_cash_index
                               or not has_payment_source_debits
                               or not has_payment_opt_out or not has_entry_templates or not has_account_institutions
                               or not has_category_scopes or not has_budget_natures)
        if not needs_migration:
            continue
        backup_dir = folder / 'schema-backups'
        backup_dir.mkdir(mode=0o700,exist_ok=True)
        if backup_dir.is_symlink() or backup_dir.is_junction():
            raise RuntimeError('Caminho de backup inválido.')
        EncryptedBackups(store).copy(path,key,backup_dir / ('antes-10026-'+token_hex(8)+'.sqlite3'),key)
        with closing(store.connect(path,key)) as db:
            AuditTrail.register(db,SimpleNamespace(audit_actor='system',audit_action='schema-10026'))
            try:
                db.execute('BEGIN IMMEDIATE')
                from migration_guard import MigrationGuard
                before = MigrationGuard.capture(db,target_card_version=Cards.SCHEMA_VERSION)
                if 'archived' not in columns:
                    db.execute('ALTER TABLE payment_methods ADD COLUMN archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN(0,1))')
                Reversals.install(db)
                CardCredits.install(db)
                from card_purchase_edits import CardPurchaseEdits
                CardPurchaseEdits.install(db)
                BetaWrites.install(db)
                MigrationGuard.verify(db,before)
                db.commit()
            except Exception:
                db.rollback()
                raise
    from beta_card_diagnostics import BetaCardDiagnostics
    with identity.transaction() as db:
        BetaCardDiagnostics.install(db)
        BetaCardDiagnostics(identity).prune(db, identity.clock())
    finance = AuthorizedFinance(identity, spaces, store, envelopes, storage)
    queries = BetaQueries(finance, Accounts.list)
    from email_verification import EmailVerification
    from transactional_mail import TransactionalMail
    verification=EmailVerification(identity,mailer if mailer is not None else TransactionalMail.from_credentials())
    from second_factors import SecondFactors
    with identity.transaction() as db:SecondFactors.install(db)
    factors=SecondFactors(identity,verification.mailer)
    api = BetaAccessApp(AccountReadApp(queries, canonical_host, session_idle_seconds=identity.IDLE), identity,
                        BetaRegistration(identity, storage.prepare, limit=limit), EntryLimits(identity),
                        BetaWrites(finance), BetaImports(finance),verification,factors=factors)
    api.retirements = envelopes.retired_workspaces
    api.workspace_root = spaces
    # Extensões do fluxo de notas (antes carregadas de outputs/layouts-notas).
    from notas_extensoes import install_all
    install_all()
    if not pages:
        return api
    app=BetaPages(api, canonical_host, public_index, investments_enabled=investments_enabled)
    # A mesma camada de investimentos validada na homologação local é carregada
    # no pacote web; a rota de comparação interna não é publicada.
    import sys
    root=str(Path(__file__).resolve().parent.parent)
    if root not in sys.path:sys.path.insert(0,root)
    from homologacao_layout_notas import apply_shared_pages
    apply_shared_pages(app)
    return app
