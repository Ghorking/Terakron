"""Explicit financial writes on an already authorized tenant transaction."""

from finance_validation import DIFFERENT_ACCOUNTS, FinanceValidationError, INVALID_AMOUNT, MISSING_DESTINATION
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from bulk_card_status import BulkCardStatus
from hmac import compare_digest, new as hmac_new
import investment_entry_lock
import json
import re
from types import SimpleNamespace

from app import Accounts
from account_types import AccountTypes
from attachments import Attachments, MAX_BYTES as MAX_ATTACHMENT_BYTES
from audit_trail import AuditTrail
from balance_safety import BalanceSafety
from budgets import Budgets
from card_payments import CardPayments
from card_purchase_edits import CardPurchaseEdits
from card_closing import CardClosing
from card_members import CardMembers
from card_recurrences import CardRecurrences
from card_fixed_series import CardFixedSeries
from card_fixed_edits import CardFixedEdits
from card_deletes import CardPurchaseDeletes
from card_editing import CardEditing
from card_plans import CardPlanCancellations
from card_refunds import CardRefunds
from card_invoice_refunds import CardInvoiceRefunds
from bulk_conference import apply_bulk_conference
from bulk_ledger_status import BulkLedgerStatus
from entry_templates import EntryTemplates
import financial_institutions
from category_removal import CategoryRemoval
from card_purchases import CardPurchases
from card_realizations import CardRealizations
from cards import Cards
from contacts import Contacts
from database_backend import IntegrityError
from entry_lifecycle import EntryLifecycle
from occurrence_dates import OccurrenceDates
from occurrence_lifecycle import OccurrenceLifecycle
from occurrence_cancellations import OccurrenceCancellations
from payment_methods import PaymentMethods
from recurrence_programming import RecurrenceProgramming
from recurrences import Recurrences
from reversals import Reversals
from transfer_recurrences import TransferRecurrences
from transfers import Transfers


class BoundAccounts(Accounts):
    def __init__(self, db, user_id, action, *, writable=False):
        # The outer boundary owns the connection and commit. No legacy schema
        # constructor, storage path or inner transaction is used per request.
        self.db = db
        self.writable = writable
        self.write_lock = nullcontext()
        self._context = SimpleNamespace(db=db, audit_actor=f'beta:{user_id}', audit_action=action)
        self.contacts = Contacts(self)
        self.recurrences = Recurrences(self)
        self.transfer_recurrences = TransferRecurrences(self)
        self.occurrence_dates = OccurrenceDates(self)
        self.occurrence_lifecycle = OccurrenceLifecycle(self)
        self.occurrence_cancellations = OccurrenceCancellations(self)
        self.recurrence_programming = RecurrenceProgramming(self)
        self.account_types = AccountTypes(self)
        self.payment_methods = PaymentMethods(self)
        self.transfers = Transfers(self)
        self.entry_lifecycle = EntryLifecycle(self)
        self.reversals = Reversals(self)
        self.budgets = Budgets(self)
        AuditTrail.register(db, self._context)

    @contextmanager
    def connect(self):
        yield self.db

    @contextmanager
    def mutation(self):
        if not self.writable:
            raise ValueError('Operação de gravação indisponível nesta consulta.')
        yield self.db


class BalanceConfirmationRequired(ValueError):
    def __init__(self, warnings, confirmation):
        super().__init__('A operação deixa a conta com saldo negativo. Confira antes de confirmar.')
        self.warnings = warnings
        self.confirmation = confirmation


import investment_records
import investment_corporate_events

class BetaWrites:
    CLASSIFICATIONS = frozenset(('category_id', 'contact_id', 'payment_method_id'))
    ATTACHMENT_UPLOAD_ACTIONS = frozenset(('attachment-upload','movement-with-attachment','edit-entry-with-attachments'))
    CONFIRMABLE_BALANCE = frozenset(('movement', 'movement-with-attachment', 'recurring', 'edit-entry', 'edit-entry-with-attachments', 'realize-entry', 'realize-occurrence', 'account-edit', 'delete-entry', 'delete-occurrence','ledger-reversal','ledger-reversal-cancel','ledger-bulk-state','investment-fund-position','investment-operation-change','investment-note-edit'))
    OCCURRENCE_FIELDS = {'request_key', 'recurrence_id', 'number', 'occurrence_kind',
                         'occurrence_signature', 'expected_revision', 'account_id',
                         'kind', 'description', 'amount', 'day'}
    CARD_FIELDS = {'request_key','name','limit','initial_balance','opening_due',
                   'payment_account_id','closing_day','due_day','closing_policy'}
    PURCHASE_FIELDS = {'request_key','card_id','description','purchased','amount','installments','realize'}
    PAYMENT_FIELDS = {'request_key','card_id','source_id','invoice_due','day','amount'}
    CARD_REALIZATION_FIELDS = {'request_key','purchase_id','expected_revision','realized_day'}
    CARD_PLAN_CANCEL_FIELDS = {'request_key','purchase_id','expected_revision','reason'}
    CARD_REFUND_FIELDS = {'request_key','purchase_id','invoice_due','day','amount','reason'}
    INSTALLMENT_CREDIT_FIELDS = (CARD_REFUND_FIELDS - {'invoice_due'}) | {'allocations'}
    ENTRY_FIELDS = {'request_key','entry_id','expected_revision','account_id','kind','description','amount','day'}
    MOVEMENT_FIELDS = {'request_key','account_id','kind','description','amount','day'}
    EDITABLE_ENTRY = """e.deleted=0 AND e.state IN (0,1,2,3)
        AND e.kind IN ('income','expense') AND e.transfer_id IS NULL
        AND m.transfer_id IS NULL AND m.recurrence_id IS NULL
        AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
        AND NOT EXISTS(SELECT 1 FROM reversals r WHERE r.movement_id=m.id OR r.original_movement_id=m.id)
        AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,m.account_id))"""
    EDITABLE_TRANSFER = """e.deleted=0 AND e.state IN (0,1,2,3) AND e.kind='transfer'
        AND t.transfer_recurrence_id IS NULL
        AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
        AND NOT EXISTS(SELECT 1 FROM reversals r WHERE r.transfer_id=t.id OR r.original_transfer_id=t.id)
        AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id,t.source_id,t.destination_id))"""
    DELETABLE_ORIGIN = """NOT EXISTS(SELECT 1 FROM reversals r
                   WHERE m.id IN (r.movement_id,r.original_movement_id) OR t.id IN (r.transfer_id,r.original_transfer_id))
        AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))"""
    CARD_PURCHASE_EDIT_FIELDS={'request_key','purchase_id','expected_revision','description','amount','day','state','installments'}
    CARD_PURCHASE_EDIT_OPTIONS={'invoice_month','scope','amount_mode'}
    FIELDS = {
        'attachment-upload': {'request_key','entry_id','name','content'},
        'attachment-remove': {'request_key','entry_id','attachment_id'},
        **{action: fields | {'request_key'} for action, fields in investment_records.FIELDS.items()},
        'recurrence-candidate-ignore': {'request_key','account','kind','key'},
        'recurrence-settings': {'request_key','recurrence_id','show_in_statement','variable_amount'},
        'investment-fund-position': {'fund_proof','account','day','quantity','request_key'},
        'investment-fund-application-quote': {'fund_proof','day'},
        'investment-fund-settlement-preview': {'fund_proof','account','day','settlement_day','invested_amount'},
        'investment-disposal-preview': {'operation','account','asset','cash_account','day','settlement_day','quantity','proceeds','receipt'},
        'investment-disposal': {'operation','account','asset','cash_account','day','settlement_day','quantity','proceeds','receipt',
                                'request_key','cash_choice','settlement_revision'},
        'investment-disposal-available': {'account','asset','day'},
        'event-attachment': {'request_key','event_kind','event_id','attachment'},  # 1.0089 r11 (P_LOTE15_12)
        'asset-nickname': {'request_key','asset','nickname'},  # 1.0089 r11 (P_LOTE15_11)  # 1.0089 r11 (P_LOTE15_06/07)
        'investment-payout-preview': {'payout_type','asset','cash_account','day','settlement_day','proceeds','receipt'},
        'investment-income-forecast': {'request_key'},
        'investment-private-payment': {'asset','cash_account','kind','settlement_day','proceeds','request_key'},
        'investment-private-payment-preview': {'asset','cash_account','kind','settlement_day','proceeds','request_key'},
        'investment-payment-units': {'asset','cash_account','quantity','request_key'},
        'investment-payment-reference': {'asset','kind','settlement_day','request_key'},
        'investment-private-estimate-preview': {'asset','cash_account','kind','settlement_day','basis',
                                                'accrual_start','tax_mode','lag','request_key'},
        'investment-payout': {'payout_type','asset','cash_account','day','settlement_day','proceeds','receipt',
                              'request_key','cash_choice','settlement_revision'},
        'investment-operation-change-preview': {'entry_id','action'},
        'btc-note-preview': {'content','account'},
        'investment-operation-change': {'entry_id','action','revision','reason','confirm_reconciled','request_key'},
        'investment-note-edit-preview': {'note'},
        'investment-note-edit': {'note','revision','settlement_day','post_irrf','method','values','items','request_key'},
        'card-fixed-series-edit-preview':{'request_key','series_id','number','expected_revision','description','amount','day','state'},
        'card-fixed-series-edit':{'request_key','series_id','number','expected_revision','description','amount','day','state','expected_signature','confirm_limit_exceeded'},
        'card-fixed-preview':(PURCHASE_FIELDS-{'installments'})|{'frequency','interval'},
        'card-fixed':(PURCHASE_FIELDS-{'installments'})|{'frequency','interval','expected_signature'},
        'card-fixed-save-preview':{'request_key','series_id','number','description','amount','day','state'},
        'card-fixed-save':{'request_key','series_id','number','description','amount','day','state','expected_signature','confirm_limit_exceeded'},
        'card-fixed-delete-preview':{'request_key','series_id','number'},
        'card-fixed-delete':{'request_key','series_id','number','expected_signature'},
        'card-member-save': {'request_key','card_id','name','kind','active','expected_revision'},
        'card-invoice-close-preview': {'request_key','card_id','invoice_due','state','reason'},
        'card-invoice-close': {'request_key','card_id','invoice_due','state','reason','expected_signature'},
        'ledger-reversal-preview': {'request_key','reference'},
        'ledger-reversal': {'request_key','reference','amount','day','description','reason','signature'},
        'ledger-reversal-cancel': {'request_key','reversal_id','reason'},
        'ledger-reversal-edit': {'request_key','reversal_id','amount','day','description','reason'},
        'ledger-reversal-cancel-preview': {'request_key','reversal_id'},
        'card-conference':{'request_key','purchase_id','expected_revision','reconciled','day','reason'},
        'ledger-bulk-conference':{'request_key','items','reconciled','day'},
        'ledger-bulk-state-preview':{'request_key','items','target','reason','confirm_reconciled','day'},
        'ledger-bulk-state':{'request_key','items','target','reason','confirm_reconciled','day','expected_signature'},
        'card-bulk-conference':{'request_key','items','reconciled','day'},
        'card-bulk-state-preview':{'request_key','items','state'},
        'card-bulk-state':{'request_key','items','state','expected_signature'},
        'card-bulk-delete-preview':{'request_key','card_id','items'},
        'import-undo-preview':{'request_key','batch_id'},
        'import-undo':{'request_key','batch_id','expected_signature','include_edited'},
        'import-undo-restore':{'request_key','batch_id'},
        'card-bulk-delete':{'request_key','card_id','items','expected_signature'},
        'card-recurring-preview': (PURCHASE_FIELDS-{'installments'})|{'count','frequency','interval'},
        'card-recurring': (PURCHASE_FIELDS-{'installments'})|{'count','frequency','interval','expected_signature'},
        'card-purchase-edit-preview': CARD_PURCHASE_EDIT_FIELDS,
        'card-purchase-edit': CARD_PURCHASE_EDIT_FIELDS | {'expected_signature','confirm_limit_exceeded'},
        'account': {'request_key', 'name', 'amount', 'initial_day', 'account_type'},
        'account-edit': {'request_key', 'account_id', 'name', 'amount', 'initial_day', 'account_type', 'expected_account'},
        'account-archive': {'request_key','account_id','active','expected_active'},
        'account-types': {'request_key','name'},
        'account-type-edit': {'request_key','type_id','name'},
        'account-type-archive': {'request_key','type_id','archived'},
        'account-type-migrate-preview': {'request_key','type_id','target_type_id'},
        'account-type-migrate': {'request_key','type_id','target_type_id','expected_signature'},
        'budget': {'request_key', 'month', 'category_id', 'amount'},
        'card-preview': CARD_FIELDS,
        'cards': CARD_FIELDS | {'expected_signature'},
        'card-purchase-preview': PURCHASE_FIELDS,
        'card-purchases': PURCHASE_FIELDS | {'expected_signature'},
        'card-payment-preview': PAYMENT_FIELDS,
        'card-payments': PAYMENT_FIELDS | {'expected_signature'},
        'card-payment-cancel-preview': {'request_key','payment_id'},
        'card-payment-cancel': {'request_key','payment_id','reason','expected_signature','confirm_limit_exceeded'},
        'card-realization-preview': CARD_REALIZATION_FIELDS,
        'card-realizations': CARD_REALIZATION_FIELDS | {'expected_signature'},
        'card-plan-cancel-preview': CARD_PLAN_CANCEL_FIELDS,
        'card-plan-cancel': CARD_PLAN_CANCEL_FIELDS | {'expected_signature'},
        'card-purchase-delete-preview': CARD_PLAN_CANCEL_FIELDS,
        'card-edit-preview': {'request_key','card_id','name','payment_account_id','limit','closing_day','due_day','closing_policy'},
        'card-edit': {'request_key','card_id','name','payment_account_id','limit','closing_day','due_day','closing_policy','expected_signature'},
        'card-purchase-delete': CARD_PLAN_CANCEL_FIELDS | {'expected_signature'},
        'card-refund-preview': CARD_REFUND_FIELDS,
        'card-invoice-refund-preview': {'request_key','card_id','day','invoice_due','amount','description'},
        'card-invoice-refund': {'request_key','card_id','day','invoice_due','amount','description','expected_signature'},
        'card-invoice-refund-repair-preview': {'request_key','purchase_id'},
        'card-invoice-refund-repair': {'request_key','purchase_id','expected_signature'},
        'card-refunds': CARD_REFUND_FIELDS | {'expected_signature'},
        'card-refund-installments-preview': INSTALLMENT_CREDIT_FIELDS,
        'card-refund-installments': INSTALLMENT_CREDIT_FIELDS | {'expected_signature'},
        'card-refund-cancel-preview': {'request_key','reversal_id'},
        'card-refund-cancel': {'request_key','reversal_id','reason','expected_signature','confirm_limit_exceeded'},
        'category-defaults': {'request_key'},
        'categories': {'request_key', 'name', 'kind'},
        'category-tree': {'request_key', 'name', 'kind', 'subcategory_name', 'goals'},
        'category-edit': {'request_key','category_id','name'},
        'category-removal-preview': {'request_key','category_id','target_category_id'},
        'category-removal': {'request_key','category_id','target_category_id','expected_signature'},
        'category-archive': {'request_key','category_id','archived'},
        'contacts': {'request_key', 'name'},
        'contact-edit': {'request_key','contact_id','name'},
        'contact-archive': {'request_key','contact_id','archived'},
        'payment-methods': {'request_key', 'name', 'kinds'},
        'payment-method-edit': {'request_key','method_id','name','kinds'},
        'payment-method-archive': {'request_key','method_id','archived'},
        'planned': {'request_key', 'account_id', 'kind', 'description', 'amount', 'expected_day'},
        'movement': MOVEMENT_FIELDS,
        'movement-with-attachment': MOVEMENT_FIELDS | {'attachment'},
        'recurring': {'request_key', 'account_id', 'kind', 'description', 'amount', 'day', 'frequency', 'interval'},
        'edit-entry': ENTRY_FIELDS,
        'edit-entry-with-attachments': ENTRY_FIELDS | {'receipt_changes'},
        'realize-entry': ENTRY_FIELDS,
        'edit-occurrence': OCCURRENCE_FIELDS,
        'realize-occurrence': OCCURRENCE_FIELDS,
        'delete-entry': {'request_key', 'entry_id', 'expected_revision', 'deleted'},
        'delete-occurrence': {'request_key','recurrence_id','number','occurrence_kind','occurrence_signature','expected_revision'},
    }

    def __init__(self, finance):
        self.finance = finance

    @staticmethod
    def install(db):
        AccountTypes.install_archive(db)
        financial_institutions.install(db)
        EntryTemplates.install(db)
        db.execute('UPDATE card_schema SET version=? WHERE id=1 AND version<?',(Cards.SCHEMA_VERSION,Cards.SCHEMA_VERSION))
        Budgets.install(db)
        CategoryRemoval.install(db)
        AuditTrail.install(db)
        db.execute('''CREATE TABLE IF NOT EXISTS beta_write_commands(
            actor INTEGER NOT NULL, request_key TEXT NOT NULL, payload_hash TEXT NOT NULL,
            result TEXT NOT NULL, PRIMARY KEY(actor,request_key)
        )''')
        db.execute('CREATE INDEX IF NOT EXISTS beta_statement_day ON movements(day,id) WHERE deleted=0')
        db.execute('''CREATE INDEX IF NOT EXISTS beta_note_cash_match ON movements(account_id,day,cents,id)
                      WHERE deleted=0 AND transfer_id IS NULL''')
        db.execute('''CREATE INDEX IF NOT EXISTS beta_planned_day ON lifecycle_entries(expected_day,id)
                      WHERE deleted=0 AND state=1 AND realized_day IS NULL''')

    def execute(self, token, workspace, action, data):
        required = self.FIELDS.get(action)
        optional = self.optional_ids(action)
        closing_fields = set()
        if action in ('card-invoice-close', 'card-invoice-close-preview'):
            closing_fields = {'payment','payment_mode'}
        if action in ('card-payments','card-payment-preview'):
            optional = optional | {'plan_id'}
        balance_fields = {'balance_confirmation'} if action in self.CONFIRMABLE_BALANCE else set()
        recurrence_fields = {'invoice_month'} if action in ('card-fixed-series-edit','card-fixed-series-edit-preview','card-fixed-save','card-fixed-save-preview') else {'first_paid','show_in_statement','variable_amount'} if action == 'recurring' else self.CARD_PURCHASE_EDIT_OPTIONS if action in ('card-purchase-edit-preview','card-purchase-edit') else {'invoice_month'} if action in ('card-purchase-preview','card-purchases') else set()
        if action=='card-purchases':recurrence_fields=recurrence_fields|{'source_entry','source_revision'}
        if action in ('card-purchase-preview','card-purchases'):recurrence_fields=recurrence_fields|{'accept_earlier_invoice'}
        if action=='contacts':recurrence_fields=recurrence_fields|{'match_existing'}
        if action=='budget':recurrence_fields=recurrence_fields|{'scope','expected_monthly','expected_default','months','expected_schedule','kind','term_end','expected_term'}
        if action in EntryTemplates.ACTIONS|EntryTemplates.PREVIEWS:recurrence_fields=recurrence_fields|{'remember_template'}
        if action in ('edit-occurrence','realize-occurrence'):recurrence_fields=recurrence_fields|{'apply_next'}
        if action=='delete-entry':recurrence_fields=recurrence_fields|{'confirm_reconciled','reason'}
        if action in ('card-fixed-delete','card-fixed-delete-preview'):recurrence_fields=recurrence_fields|{'reason'}
        if action in ('card-preview','cards','card-edit','card-edit-preview'):recurrence_fields=recurrence_fields|{'initial_day'}
        if action in ('card-preview','cards'):recurrence_fields=recurrence_fields|{'registration_members'}
        if action in ('account','account-edit'):optional_fields={'institution_code'}
        elif action == 'edit-entry':optional_fields={'return_to_plan'}
        elif action == 'category-edit':optional_fields={'kind'}
        elif action in ('asset-add','asset-edit'):optional_fields=investment_records.IDENTIFIERS|{'nickname'}|({'asset_class'} if action=='asset-edit' else set())
        elif action=='position-add':optional_fields={'average_price'}
        elif action=='position-edit':optional_fields={'average_price','remove','new_account'}
        elif action=='event-add':optional_fields=investment_corporate_events.OPTIONAL_FIELDS|{'attachment'}
        elif action=='investment-private-estimate-preview':optional_fields={'nominal','amortization'}
        elif action=='investment-fund-position':optional_fields={'target_asset','average_price','invested_amount','reference_quote','settlement_day','cash_choice','cash_candidate','settlement_revision','fixed_terms','asset_terms','attachment'}
        elif action=='investment-fund-settlement-preview':optional_fields={'fixed_terms','asset_terms','target_asset'}
        elif action=='investment-disposal-preview':optional_fields={'gross','irrf','iof','other_costs'}
        elif action=='investment-disposal':optional_fields={'cash_candidate','gross','irrf','iof','other_costs','attachment'}
        elif action=='investment-payout':optional_fields={'cash_candidate','attachment'}
        elif action in ('investment-disposal','investment-payout','investment-private-payment'):optional_fields={'cash_candidate'}
        elif action in ('investment-operation-change-preview','investment-operation-change'):optional_fields={'values'}
        elif action in ('category-removal','category-removal-preview'):optional_fields={'child_targets'}
        else:optional_fields=set()
        if required is None or type(data) is not dict or not required <= data.keys() <= required | optional | balance_fields | recurrence_fields | closing_fields | optional_fields:
            raise FinanceValidationError('Operação inválida.')
        data = dict(data)
        if action=='investment-fund-application-quote':
            from fund_registration import quote_on_application
            self.finance.require_write_access(token,workspace)
            return quote_on_application(data,token,workspace)
        if action=='investment-fund-settlement-preview':
            from fund_settlement import plan
            self.finance.require_write_access(token,workspace)
            with self.finance.connection(token,workspace) as db:
                return plan(db,data,token,workspace)
        if action=='investment-disposal-preview':
            from investment_disposals import plan
            self.finance.require_write_access(token,workspace)
            with self.finance.connection(token,workspace) as db:
                return plan(db,data)
        if action=='investment-disposal-available':
            # 1.0089 r11: posição disponível na conta e na data, para o atalho Tudo e a dica da quantidade.
            from investment_disposals import available_position
            self.finance.require_write_access(token,workspace)
            with self.finance.connection(token,workspace) as db:
                return available_position(db,data)
        if action=='investment-payout-preview':
            from investment_payouts import plan
            self.finance.require_write_access(token,workspace)
            with self.finance.connection(token,workspace) as db:
                return plan(db,data)
        if action=='investment-income-forecast':
            from account_dates import today_in_sao_paulo
            from investment_income_calendar import calendar, instruments
            from investment_income_forecasts import reconcile, sync
            from investment_income_treasury import estimate
            from investment_private_cash import agenda, catalog, details
            self.finance.require_write_access(token,workspace)
            today = today_in_sao_paulo()
            with self.finance.connection(token,workspace) as db:
                snapshot = instruments(db)
                titles = catalog(db)
                from investment_payment_sync import prepare,scheduled,refresh
                held = prepare(db,titles,today)
            events, coverage = calendar(snapshot,today)
            debt_events, unavailable = agenda(held,today)
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=4) as pool:
                payments=dict(zip(held,pool.map(lambda title: scheduled(title,today,debt_events),held.values())))
            with self.finance.bound(token,workspace,write=True) as (db,context):
                accounts = BoundAccounts(db,context.user_id,action,writable=True)
                current = instruments(db)
                reconcile(db,accounts,today)
                items = sync(db,accounts,{event:source for event,source in events.items()
                                          if current.get(event[0])==snapshot[event[0]]},today)
                live=catalog(db)
                waiting,changed=refresh(db,accounts,live,{a:v for a,v in payments.items() if live.get(a)==held[a]},today)
                reconcile(db,accounts,today)
                treasury_rows=estimate(db,today)
                private_titles,private_rows = details(db,catalog(db),debt_events,today)
                registered={(row['asset'],row['cash_account'],row['payment']) for row in private_rows if row['status']!='Previsão removida'}
                items.extend(row for row in treasury_rows if (row['asset'],row['cash_account'],row['payment']) not in registered)
                items.extend(private_rows)
                items.extend(v for v in waiting if not any((i['asset'],i['cash_account'],i['payment'],i['label'])==
                    (v['asset'],v['cash_account'],v['payment'],v['label']) for i in items))
                items.sort(key=lambda item:(item['payment'],item['name'],item['cash_account']))
            return dict(coverage,forecasts=items[:150],remaining=max(0,len(items)-150),
                        private_titles=private_titles,payments_changed=changed,anbima_unavailable=unavailable)
        if action in ('investment-private-payment','investment-private-payment-preview'):
            from account_dates import today_in_sao_paulo
            from investment_private_cash import candidate_id, catalog, credits_on_day, save, validate
            self.finance.require_write_access(token,workspace)
            today = today_in_sao_paulo()
            with self.finance.connection(token,workspace) as db:
                titles = catalog(db)
            contract = validate(titles,data,today)
            if action.endswith('-preview'):
                _,account,_,day,_ = contract
                with self.finance.connection(token,workspace) as db:
                    matches = credits_on_day(db,account,day) if day<=today.isoformat() else []
                if len(matches)>50:
                    raise FinanceValidationError('Há muitos créditos compatíveis. Confira o Extrato.')
                return dict(matches=[dict(id=candidate_id(row),description=row[1],cents=row[2]) for row in matches])
            with self.finance.bound(token,workspace,write=True) as (db,context):
                accounts = BoundAccounts(db,context.user_id,action,writable=True)
                return save(db,accounts,contract,titles[contract[0]],today,data.get('cash_candidate'))
        if action=='investment-payment-units':
            from investment_disposals import number
            from investment_private_cash import catalog
            from investment_payment_sync import PRIVATE,reported_units
            self.finance.require_write_access(token,workspace)
            with self.finance.bound(token,workspace,write=True) as (db,context):
                asset=number(data['asset'],'o ativo','asset')
                account=number(data['cash_account'],'a conta','cash_account')
                if catalog(db).get(asset,{}).get('kind') not in PRIVATE:
                    raise FinanceValidationError('Escolha um título privado.')
                return dict(quantity=str(reported_units(db,asset,account,data['quantity'])))
        if action=='investment-payment-reference':
            from account_dates import today_in_sao_paulo
            from fund_registration import application_day
            from investment_disposals import number
            from investment_private_cash import catalog
            from investment_payment_reference import reference
            self.finance.require_write_access(token,workspace)
            asset = number(data['asset'],'o título','asset')
            day = application_day(data['settlement_day'],'settlement_day')
            with self.finance.connection(token,workspace) as db:
                title = catalog(db).get(asset)
            return reference(title,data['kind'],day,today_in_sao_paulo()) if title else {}
        if action=='investment-private-estimate-preview':
            from account_dates import today_in_sao_paulo
            from investment_disposals import number
            from investment_private_cash import catalog
            from investment_private_estimate import PRODUCTS, estimate, inputs
            self.finance.require_write_access(token,workspace)
            today = today_in_sao_paulo()
            asset = number(data['asset'],'o título','asset')
            with self.finance.connection(token,workspace) as db:
                title = catalog(db).get(asset)
                if not title or title['kind'] not in PRODUCTS:
                    raise FinanceValidationError('Escolha um título de renda fixa com contrato cadastrado.')
                if title['kind']=='Tesouro Direto':
                    from investment_issue_estimate import treasury
                    return treasury(db,title,data,today)
                terms = inputs(db,title,data,today)
            return estimate(title,terms,today,data['tax_mode'],data['lag'],data.get('amortization',''))
        if action=='investment-note-edit-preview':
            from investment_note_edit import note_number, preview
            self.finance.require_write_access(token,workspace)
            with self.finance.bound(token,workspace) as (db,context):
                return preview(db,note_number(data['note']))
        if action=='btc-note-preview':
            # r70: leitura da nota de aluguel (BTC); só prévia, os registros seguem pelo fluxo de provento.
            from btc_notes import preview as btc_preview
            self.finance.require_write_access(token,workspace)
            with self.finance.bound(token,workspace) as (db,context):
                return btc_preview(db,data['content'],str(data.get('account') or '') or None)
        if action=='investment-operation-change-preview':
            from investment_operation_changes import inspection, open_operation
            self.finance.require_write_access(token,workspace)
            with self.finance.bound(token,workspace) as (db,context):
                if data['action']=='open':
                    return open_operation(db,data['entry_id'])
                return inspection(db,BoundAccounts(db,context.user_id,action),data)[0]
        remember_template=data.pop('remember_template',False)
        if type(remember_template) is not bool:raise FinanceValidationError('Opção de modelo inválida.')
        if 'return_to_plan' in data and type(data['return_to_plan']) is not bool:
            raise FinanceValidationError('Status inválido.')
        if 'match_existing' in data and type(data['match_existing']) is not bool:raise FinanceValidationError('Opção de contato inválida.')
        if 'first_paid' in data and type(data['first_paid']) is not bool:
            raise FinanceValidationError('Estado inicial da recorrência inválido.')
        confirmation = data.pop('balance_confirmation', '')
        if confirmation and (not isinstance(confirmation, str) or not re.fullmatch(r'[a-f0-9]{64}', confirmation)):
            raise FinanceValidationError('Confirmação de saldo inválida.')
        for name in optional & data.keys():
            value = data[name]
            if value is not None and (type(value) is not int or not 1 <= value <= 2**63 - 1):
                raise FinanceValidationError('Classificação inválida.')
        key = data['request_key']
        if not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{10,100}', key):
            raise FinanceValidationError('Identificador da operação inválido.')
        if action=='account-type-migrate-preview':
            with self.finance.bound(token,workspace) as (db,context):
                return BoundAccounts(db,context.user_id,action).account_types.migration_plan(db,data['type_id'],data['target_type_id'])
        if action=='ledger-bulk-state-preview':
            with self.finance.bound(token,workspace) as (db,context):
                return BulkLedgerStatus(BoundAccounts(db,context.user_id,action)).preview(data)[0]
        if action=='category-removal-preview':
            with self.finance.bound(token,workspace) as (db,context):
                return CategoryRemoval.preview(db,data['category_id'],data['target_category_id'],data.get('child_targets'))[0]
        if action=='card-bulk-state-preview':
            with self.finance.bound(token, workspace) as (db, context):
                return BulkCardStatus(BoundAccounts(db, context.user_id, action)).preview(db,data)
        if action=='import-undo-preview':
            import import_undo
            with self.finance.bound(token,workspace) as (db,context):
                if not data['batch_id']:return {'batches':import_undo.batches(db)}
                return import_undo.preview(db,data['batch_id'])
        if action=='card-bulk-delete-preview':
            with self.finance.bound(token,workspace) as (db,context):
                return CardPurchaseDeletes(BoundAccounts(db,context.user_id,action)).preview_batch(db,data)
        if action=='ledger-reversal-preview':
            with self.finance.bound(token, workspace) as (db, context):
                investment_entry_lock.guard(db, action, data)
                accounts = BoundAccounts(db, context.user_id, action)
                self._ledger_reversal_accounts(db, accounts, data['reference'])
                return accounts.reversals.preview(data['reference'])
        if action=='ledger-reversal-cancel-preview':
            with self.finance.bound(token, workspace) as (db, context):
                accounts = BoundAccounts(db, context.user_id, action)
                reversal = self._ledger_reversal_record(db, accounts, data['reversal_id'])
                original = accounts.reversals.original(db, reversal['original_reference'])
                return {'original': {key: original[key] for key in ('description','day','cents')},
                        'canceled': reversal['canceled']}
        if action in ('card-preview', 'card-purchase-preview', 'card-payment-preview', 'card-payment-cancel-preview',
                      'card-realization-preview', 'card-plan-cancel-preview', 'card-refund-preview','card-invoice-refund-preview','card-invoice-refund-repair-preview',
                      'card-refund-cancel-preview', 'card-refund-installments-preview', 'card-purchase-delete-preview', 'card-edit-preview', 'card-purchase-edit-preview', 'card-invoice-close-preview', 'card-recurring-preview','card-fixed-preview','card-fixed-save-preview','card-fixed-delete-preview','card-fixed-series-edit-preview'):
            with self.finance.bound(token, workspace) as (db, context):
                accounts = BoundAccounts(db, context.user_id, action)
                if action=='card-invoice-refund-preview':
                    return CardInvoiceRefunds(accounts).preview(data)
                if action=='card-invoice-refund-repair-preview':
                    quote = CardInvoiceRefunds(accounts).repair_preview(data)
                    return {key:quote[key] for key in ('signature','previous_cents','projected_cents')}
                if action=='card-fixed-series-edit-preview':return CardFixedEdits(accounts).preview(data)
                if action=='card-fixed-preview':return CardFixedSeries(accounts).preview(data)
                if action=='card-fixed-save-preview':return CardFixedSeries(accounts).entry_preview(data)[0]
                if action=='card-fixed-delete-preview':return CardFixedSeries(accounts).delete_preview(data)
                if action == 'card-recurring-preview':return CardRecurrences(accounts).preview(data)
                if action == 'card-invoice-close-preview':
                    return CardClosing(accounts).preview(data)
                if action == 'card-purchase-edit-preview':
                    return CardPurchaseEdits(accounts).preview(data)
                if action == 'card-edit-preview':
                    return CardEditing(accounts).preview(data)
                if action == 'card-purchase-delete-preview':
                    return CardPurchaseDeletes(accounts).preview(data)
                if action == 'card-preview':
                    return Cards(accounts).preview_registration(self._card_payload(accounts, data, key))
                if action == 'card-payment-preview':
                    return CardPayments(accounts).preview(data)
                if action == 'card-payment-cancel-preview':
                    return CardPayments(accounts).preview_cancel(data['payment_id'])
                if action == 'card-realization-preview':
                    return CardRealizations(accounts).preview(data)
                if action == 'card-plan-cancel-preview':
                    return CardPlanCancellations(accounts).preview(data)
                if action == 'card-refund-preview':
                    return CardRefunds(accounts).preview(dict(data, mode='credit_invoice'))
                if action == 'card-refund-installments-preview':
                    return CardRefunds(accounts).preview(dict(data, mode='cancel_future'))
                if action == 'card-refund-cancel-preview':
                    return CardRefunds(accounts).preview_cancel(data['reversal_id'])
                return CardPurchases(accounts).preview(data)
        payload_hash = sha256(json.dumps([action,data,{'remember_template':True}] if remember_template else [action,data],sort_keys=True).encode()).hexdigest()

        prepared_attachments, removed_attachments = (), ()
        investment_receipt = action=='investment-fund-position' and 'attachment' in data
        event_receipt = action in ('event-add','event-attachment') and data.get('attachment') is not None  # 1.0089 r7/r11
        operation_receipt = action in ('investment-disposal','investment-payout') and data.get('attachment') is not None  # 1.0089 r9
        if investment_receipt and (not isinstance(data.get('asset_terms'),dict) or data['asset_terms'].get('kind')!='other'):
            raise FinanceValidationError('O comprovante precisa de uma compra de outros ativos vinculada ao Extrato.')
        if action in self.ATTACHMENT_UPLOAD_ACTIONS or investment_receipt or event_receipt or operation_receipt:
            self.finance.require_write_access(token, workspace)
            prepared_attachments, removed_attachments = self.prepare_attachments(action,data)
        backup = {'category_backup':True} if action=='category-removal' or (action in ('payout-backfill','note-consolidate') and data.get('confirm') in ('sim','desfazer')) else {}
        with self.finance.bound(token, workspace, write=True, **backup) as (db, context):
            request = (context.user_id, key)
            prior = db.execute('SELECT payload_hash,result FROM beta_write_commands WHERE actor=? AND request_key=?',
                               request).fetchone()
            if prior:
                if prior[0] != payload_hash:
                    raise FinanceValidationError('Identificador já usado para outros dados.')
                replay=json.loads(prior[1])
                if 'goal_notices' in replay:replay['goal_notices']=[]
                return replay
            investment_entry_lock.guard(db, action, data)

            if action in ('account', 'account-edit', 'planned', 'movement', 'movement-with-attachment', 'recurring',
                          'edit-entry', 'edit-entry-with-attachments', 'realize-entry', 'edit-occurrence', 'realize-occurrence'):
                amount = data['amount']
                if not isinstance(amount, str) or not re.fullmatch(
                        r'[+-]?(?:[0-9]+(?:[.,][0-9]{1,2})?|[1-9][0-9]{0,2}(?:\.[0-9]{3})+,[0-9]{1,2})',
                        amount.strip()):
                    raise FinanceValidationError(INVALID_AMOUNT, field='amount')

            accounts = BoundAccounts(db, context.user_id, action, writable=True)
            from budget_notices import BudgetNotices
            goal_before=BudgetNotices.before(accounts,action,data)
            def confirm_balance(before, after):
                self._confirm_balance(token, workspace, action, data, before, after, confirmation)

            if action == 'asset-nickname':
                import investment_nicknames
                asset_id = data['asset']
                if not (isinstance(asset_id,str) and asset_id.isdigit()) or not db.execute('SELECT 1 FROM investment_assets WHERE id=?',(int(asset_id),)).fetchone():
                    raise FinanceValidationError('Selecione um ativo cadastrado.',field='asset')
                if not isinstance(data['nickname'],str):
                    raise FinanceValidationError('Apelido inválido.',field='nickname')
                investment_nicknames.store(db,int(asset_id),data['nickname'])
                result = {'saved':True}
            elif action == 'event-attachment':
                from investment_event_receipts import replace as replace_event_receipt
                result = {'saved':True,'attachment_id':replace_event_receipt(db,data['event_kind'],data['event_id'],prepared_attachments[0])}
            elif action in investment_records.FIELDS:
                result = investment_records.save(db,action,data,context.user_id)
                if action=='event-add':
                    event_ref=result.pop('event_ref',None)
                    if event_receipt and event_ref:
                        from investment_event_receipts import insert as insert_event_receipt
                        result['attachment_id']=insert_event_receipt(db,event_ref[0],event_ref[1],prepared_attachments[0])
            elif action == 'recurrence-candidate-ignore':
                from recurrence_detection import ignore
                result = ignore(db,data)
            elif action == 'recurrence-settings':
                from recurrence_settings import update as update_settings
                result = update_settings(db,data)
            elif action == 'investment-fund-position':
                cash_fields={'cash_choice','cash_candidate','settlement_revision'}
                if (cash_fields | {'fixed_terms','asset_terms'}) & data.keys():
                    if not {'invested_amount','settlement_day','cash_choice','settlement_revision'}<=data.keys():
                        raise FinanceValidationError('Confira os dados da liquidação da aplicação.')
                    from fund_settlement import commit
                    result = commit(db,data,token,workspace,accounts,confirm_balance)
                    if investment_receipt:
                        try:
                            if result['cash_state']=='planned':
                                from investment_purchase_receipts import insert
                                result['attachment_id'] = insert(db,result['entry_id'],prepared_attachments[0])
                            else:
                                parent = Attachments.entry_parent(db,result['entry_id'])
                                result['attachment_id'] = Attachments.insert(db,parent,prepared_attachments[0])
                            db.execute("""UPDATE investment_receipt_terms SET terms=json_set(terms,'$.attachment_id',?)
                                          WHERE account=? AND asset=? AND day=?""",
                                       (result['attachment_id'],int(data['account']),result['asset_id'],data['day']))
                        except ValueError as error:
                            raise FinanceValidationError(str(error)) from error
                else:
                    from fund_registration import save_position
                    result = save_position(db,data,token,workspace)
            elif action == 'investment-disposal':
                from investment_disposals import commit
                result = commit(db,data,accounts)
                if operation_receipt:self._operation_receipt(db,result,prepared_attachments[0])
            elif action == 'investment-payout':
                from investment_payouts import commit
                result = commit(db,data,accounts)
                if operation_receipt:self._operation_receipt(db,result,prepared_attachments[0])
            elif action == 'investment-operation-change':
                from investment_operation_changes import apply
                result = apply(db,accounts,data,confirm_balance)
            elif action == 'investment-note-edit':
                from investment_note_edit import apply as edit_note
                result = edit_note(db,accounts,data,confirm_balance)
            elif action == 'attachment-upload':
                try:
                    parent = Attachments.entry_parent(db,data['entry_id'])
                    result = {'id': Attachments.insert(db,parent,prepared_attachments[0])}
                except ValueError as error:
                    raise FinanceValidationError(str(error)) from error
            elif action == 'attachment-remove':
                identity = data['attachment_id']
                if not isinstance(identity,str) or not re.fullmatch(r'[0-9a-f]{32}',identity):
                    raise FinanceValidationError('Comprovante inválido.')
                try:
                    result = Attachments(accounts).remove_from_entry(data['entry_id'],identity)
                except ValueError as error:
                    raise FinanceValidationError(str(error)) from error
            elif action == 'delete-occurrence':
                kind, rid, number = data['occurrence_kind'], data['recurrence_id'], data['number']
                if any(type(v) is not int or not 1 <= v <= 2**63-1 for v in (rid, number)):
                    raise FinanceValidationError('Ocorrência inválida.')
                current = accounts.occurrence_lifecycle.peek(kind, rid, number)
                if current['id'] is not None or current['deleted']:
                    raise FinanceValidationError('A ocorrência mudou. Reabra antes de excluir.')
                if current['revision'] != data['expected_revision'] or current['occurrence_signature'] != data['occurrence_signature']:
                    raise FinanceValidationError('A ocorrência mudou. Reabra antes de excluir.')
                if current['realized']:
                    entry = accounts.entry_lifecycle.adopt(movement_id=current['movement_id'], transfer_id=current['transfer_id'])
                    foreign = 'transfer_recurrence_id' if kind == 'transfer' else 'recurrence_id'
                    db.execute('INSERT INTO lifecycle_occurrences(entry_id,'+foreign+',number) VALUES(?,?,?)', (entry['id'], rid, number))
                else:
                    cents = current['cents']
                    payload = dict(request_key=sha256(('materialize:' + key).encode()).hexdigest(),
                    occurrence_kind=kind, recurrence_id=rid, number=number,
                    occurrence_signature=current['occurrence_signature'], expected_revision=current['revision'],
                    kind=current['kind'], account_id=current['account_id'], destination_id=current['destination_id'],
                    description=current['description'], amount=f'{cents//100}.{cents%100:02d}',
                    expected_day=current['expected_day'], state=1, category_id=current['category_id'],
                        contact_id=current['contact_id'], payment_method_id=current['payment_method_id'], reason='')
                    entry = accounts.occurrence_lifecycle.save(payload)
                result = self._set_deleted_entry(db, accounts,
                    dict(entry_id=entry['id'], expected_revision=entry['revision'], deleted=True), confirm_balance)
            elif action in ('ledger-reversal','ledger-reversal-cancel','ledger-reversal-edit'):
                if action in ('ledger-reversal-cancel','ledger-reversal-edit'):
                    reversal = self._ledger_reversal_record(db, accounts, data['reversal_id'])
                    reference = reversal['original_reference']
                else:
                    reference = data['reference']
                ids = self._ledger_reversal_accounts(db, accounts, reference)
                before = self._balances(db, ids)
                scoped = sha256(f'{action}:{context.user_id}:{key}'.encode()).hexdigest()
                command = dict(data, request_key=scoped, confirmed=True)
                result = (accounts.reversals.cancel(command) if action=='ledger-reversal-cancel'
                          else accounts.reversals.edit(command) if action=='ledger-reversal-edit'
                          else accounts.reversals.save(command))
                confirm_balance(before, self._balances(db, ids))
            elif action == 'delete-entry':
                result = self._set_deleted_entry(db, accounts, data, confirm_balance,require_reason=False)
            elif action == 'account':
                if accounts.parse_amount(data['amount']) < 0:
                    raise FinanceValidationError('Saldo inicial negativo exige confirmação na interface.')
                accounts.create(data['name'], data['amount'], data['initial_day'],
                                accounts.validate_type(data['account_type']))
                account_id = db.execute('SELECT id FROM accounts WHERE name=?', (data['name'].strip(),)).fetchone()[0]
                if 'institution_code' in data:
                    financial_institutions.link(db, account_id, data['institution_code'])
                result = {'id': account_id}
            elif action == 'account-types':
                try:
                    result = {'id': accounts.account_types.save({'name':data['name']})}
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um tipo de conta com esse nome.') from error
            elif action == 'account-type-migrate':
                result=accounts.account_types.migrate_and_delete(data)
            elif action == 'account-type-archive':
                result=accounts.account_types.set_archived(db,data['type_id'],data['archived'])
            elif action == 'account-type-edit':
                try:
                    result = {'id': accounts.account_types.save({'type_id':data['type_id'],'name':data['name']})}
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um tipo de conta com esse nome.') from error
            elif action == 'account-archive':
                aid = data['account_id']
                row = db.execute('SELECT active FROM accounts WHERE id=?',(aid,)).fetchone()
                if not row or bool(row[0]) != data['expected_active'] or type(data['active']) is not bool:
                    raise FinanceValidationError('O cadastro mudou. Atualize antes de continuar.')
                if not data['active'] and db.execute('''SELECT 1 FROM cards c JOIN accounts a ON a.id=c.account_id
                    WHERE c.payment_account_id=? AND a.active=1 AND NOT EXISTS(
                        SELECT 1 FROM card_payment_account_opt_out u WHERE u.card_id=c.id)''',(aid,)).fetchone():
                    raise FinanceValidationError('Esta conta está vinculada a cartão ativo. Altere a conta vinculada primeiro.')
                if not data['active'] and db.execute('''SELECT 1 FROM card_payment_plans p
                    JOIN cards c ON c.id=p.card_id JOIN accounts a ON a.id=c.account_id
                    WHERE p.source_id=? AND p.payment_id IS NULL AND a.active=1 LIMIT 1''',(aid,)).fetchone():
                    raise FinanceValidationError('Esta conta tem pagamento de fatura previsto. Confira o pagamento antes de arquivar a conta.')
                if data['active'] and db.execute('''SELECT 1 FROM cards c JOIN accounts bank ON bank.id=c.payment_account_id
                    WHERE c.account_id=? AND (bank.active=0 OR COALESCE(bank.initial_day,'')='') AND NOT EXISTS(
                        SELECT 1 FROM card_payment_account_opt_out u WHERE u.card_id=c.id)''',(aid,)).fetchone():
                    raise FinanceValidationError('Reative a conta de pagamento com saldo inicial definido ou escolha outra antes de reativar o cartão.')
                accounts.set_active(dict(account_id=aid,active=data['active']))
                result = dict(account_id=aid,active=data['active'])
            elif action == 'account-edit':
                result = self._edit_account(db, accounts, data, confirm_balance)
            elif action == 'budget':
                accounts.budgets.save(data)
                result = {'month': data['month'], 'category_id': data['category_id']}
            elif action == 'cards':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia do cadastro antes de confirmar.')
                scoped_key = sha256(f'beta-card:{context.user_id}:{key}'.encode()).hexdigest()
                result = Cards(accounts).create(self._card_payload(accounts, data, scoped_key))
            elif action=='card-fixed-series-edit':
                scoped_key=sha256(f'{action}:{context.user_id}:{key}'.encode()).hexdigest()
                result=CardFixedEdits(accounts).save(dict(data,command_key=scoped_key,confirmed=True))
            elif action in ('card-fixed','card-fixed-save','card-fixed-delete'):
                scoped_key=sha256(f'{action}:{context.user_id}:{key}'.encode()).hexdigest()
                method={'card-fixed':'create','card-fixed-save':'save_entry','card-fixed-delete':'delete'}[action]
                result=getattr(CardFixedSeries(accounts),method)(dict(data,command_key=scoped_key,confirmed=True))
            elif action == 'card-recurring':
                scoped_key=sha256(f'beta-card-recurring:{context.user_id}:{key}'.encode()).hexdigest()
                result=CardRecurrences(accounts).create(dict(data,command_key=scoped_key,confirmed=True))
            elif action == 'card-purchases':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira as parcelas antes de confirmar.')
                scoped_key = sha256(f'beta-card-purchase:{context.user_id}:{key}'.encode()).hexdigest()
                source=data.pop('source_entry',None)
                revision=data.pop('source_revision',None)
                if source is not None or revision is not None:
                    if not source or not revision or not re.fullmatch(r'[1-9][0-9]{0,17}',source) or not re.fullmatch(r'[0-9]{1,18}',revision):
                        raise FinanceValidationError('Referência do lançamento de origem inválida.')
                    allowed=db.execute('SELECT 1 FROM lifecycle_entries e LEFT JOIN movements m ON m.id=e.movement_id WHERE e.id=? AND e.kind=? AND '+self.EDITABLE_ENTRY,(int(source),'expense')).fetchone()
                    if not allowed:raise FinanceValidationError('Somente uma despesa bancária avulsa e não conciliada pode ser movida para cartão.')
                    self._set_deleted_entry(db,accounts,dict(entry_id=int(source),expected_revision=int(revision),deleted=True,reason='Movido para cartão'),confirm_balance)
                result = CardPurchases(accounts).create(dict(data, command_key=scoped_key,
                    confirm_plan=True, confirm_realization=data['realize']))
                if source is not None:
                    db.execute('CREATE TABLE IF NOT EXISTS card_entry_moves(entry_id INTEGER PRIMARY KEY, command_key TEXT NOT NULL UNIQUE)')
                    db.execute('INSERT INTO card_entry_moves VALUES(?,?)',(int(source),scoped_key))
            elif action == 'card-payments':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia antes de confirmar o pagamento.')
                scoped_key = sha256(f'beta-card-payment:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardPayments(accounts).pay(dict(data, command_key=scoped_key, confirmed=True))
            elif action == 'card-payment-cancel':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia antes de cancelar o pagamento.')
                result = CardPayments(accounts).cancel(dict(data, confirmed=True))
            elif action == 'card-realizations':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira as parcelas da realização antes de confirmar.')
                scoped_key = sha256(f'beta-card-realization:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardRealizations(accounts).realize(dict(data, command_key=scoped_key,
                    confirm_realization=True, confirm_calendar_change=True))
            elif action=='ledger-bulk-state':
                result=BulkLedgerStatus(accounts).apply(self,db,data,key,confirm_balance)
            elif action=='card-bulk-state':
                scoped_key=sha256(f'{context.user_id}:{key}'.encode()).hexdigest()
                result=BulkCardStatus(accounts).apply(db,data,scoped_key)
            elif action in ('import-undo','import-undo-restore'):
                import import_undo
                change=lambda payload:self._set_deleted_entry(db,accounts,payload,confirm_balance,track_balance=False,require_reason=False)
                if action=='import-undo':
                    result=import_undo.undo(db,accounts,data['batch_id'],data['expected_signature'],data['include_edited'],change)
                else:
                    result=import_undo.restore(db,data['batch_id'],change)
            elif action=='card-bulk-delete':
                scoped_key=sha256(f'beta-card-bulk-delete:{context.user_id}:{key}'.encode()).hexdigest()
                result=CardPurchaseDeletes(accounts).delete_batch(db,data,scoped_key)
            elif action in ('ledger-bulk-conference','card-bulk-conference'):
                result=apply_bulk_conference(accounts,db,data,cards=action=='card-bulk-conference')
            elif action == 'card-conference':
                result=CardPurchaseEdits(accounts).conference(data)
            elif action == 'card-purchase-edit':
                scoped_key=sha256(f'beta-card-purchase-edit:{context.user_id}:{key}'.encode()).hexdigest()
                result=CardPurchaseEdits(accounts).save(dict(data,command_key=scoped_key,confirmed=True))
            elif action == 'card-invoice-close':
                result=CardClosing(accounts).save(dict(data,command_key=key,confirmed=True))
            elif action == 'card-member-save':
                result=CardMembers(accounts).save(data)
            elif action == 'card-edit':
                result = CardEditing(accounts).save(data)
            elif action == 'card-purchase-delete':
                result = CardPurchaseDeletes(accounts).delete(dict(data, command_key=key, confirmed=True))
            elif action == 'card-plan-cancel':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia antes de cancelar a compra prevista.')
                scoped_key = sha256(f'beta-card-plan-cancel:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardPlanCancellations(accounts).cancel(dict(data, command_key=scoped_key, confirmed=True))
            elif action == 'card-invoice-refund-repair':
                scoped_key = sha256(f'beta-card-invoice-refund-repair:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardInvoiceRefunds(accounts).repair(dict(data, command_key=scoped_key))
            elif action == 'card-invoice-refund':
                scoped_key = sha256(f'beta-card-invoice-refund:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardInvoiceRefunds(accounts).save(dict(data, command_key=scoped_key))
            elif action in ('card-refunds', 'card-refund-installments'):
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia antes de registrar o crédito.')
                scoped_key = sha256(f'beta-card-refund:{context.user_id}:{key}'.encode()).hexdigest()
                mode = 'credit_invoice' if action == 'card-refunds' else 'cancel_future'
                result = CardRefunds(accounts).save(dict(data, mode=mode, command_key=scoped_key, confirmed=True))
            elif action == 'card-refund-cancel':
                if not re.fullmatch(r'[a-f0-9]{64}', data['expected_signature']):
                    raise FinanceValidationError('Confira a prévia antes de cancelar o crédito.')
                scoped_key = sha256(f'beta-card-refund-cancel:{context.user_id}:{key}'.encode()).hexdigest()
                result = CardRefunds(accounts).cancel(dict(data, command_key=scoped_key, confirmed=True))
            elif action == 'category-defaults':
                accounts.seed_categories()
                result = {}
            elif action == 'categories':
                try:
                    category_id = accounts.create_category(data)
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe uma categoria com esse nome neste ramo.') from error
                result = {'id': category_id}
            elif action == 'category-tree':
                try:
                    result = self._create_category_tree(db, accounts, data)
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe uma categoria com esse nome neste ramo.') from error
            elif action == 'category-removal':
                try:
                    result=CategoryRemoval.execute(db,data)
                except IntegrityError as error:
                    raise FinanceValidationError('Há vínculos incompatíveis. A transferência foi cancelada.') from error
            elif action == 'category-edit':
                try:
                    accounts.edit_category(data)
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe uma categoria com esse nome neste ramo.') from error
                result = {}
            elif action == 'category-archive':
                accounts.archive_category(data)
                result = {}
            elif action == 'contacts':
                try:
                    matched=False
                    if data.get('match_existing'):
                        from unicodedata import normalize
                        if not isinstance(data.get('name'),str) or not 1<=len(data['name'].strip())<=120:raise FinanceValidationError('Informe nome ou razão social com até 120 caracteres.')
                        name=normalize('NFC',data['name'].strip()).casefold()
                        matches=[r for r in db.execute('SELECT id,name,archived FROM contacts') if normalize('NFC',r[1].strip()).casefold()==name]
                        active=[r for r in matches if not r[2]]
                        if len(active)>1:raise FinanceValidationError('Há mais de um contato com esse nome. Volte ao lançamento e escolha na lista completa.')
                        if matches and not active:raise FinanceValidationError('Esse contato está arquivado. Reative-o em Cadastros → Pagadores e recebedores.')
                        if active:contact_id=active[0][0];matched=True
                    if not matched:contact_id = accounts.contacts.create(data)
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um contato com esse nome ou documento.') from error
                result = {'id': contact_id}
                if data.get('match_existing'):result['matched_existing']=matched
            elif action == 'contact-edit':
                try:
                    accounts.contacts.save({'name':data['name']},data['contact_id'])
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um contato com esse nome.') from error
                result = {}
            elif action == 'contact-archive':
                accounts.contacts.archive(data)
                result = {}
            elif action == 'payment-method-archive':
                accounts.payment_methods.archive(data)
                result = {}
            elif action == 'payment-methods':
                if (not isinstance(data['kinds'], list) or not data['kinds']
                        or any(not isinstance(kind, str) or kind not in PaymentMethods.KINDS for kind in data['kinds'])):
                    raise FinanceValidationError('Selecione a natureza deste meio de pagamento.')
                try:
                    method_id = accounts.payment_methods.create({'name':data['name'],'kinds':data['kinds']})
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um meio de pagamento com esse nome.') from error
                result = {'id': method_id}
            elif action == 'payment-method-edit':
                if (not isinstance(data['kinds'], list) or not data['kinds']
                        or any(not isinstance(kind, str) or kind not in PaymentMethods.KINDS for kind in data['kinds'])):
                    raise FinanceValidationError('Selecione ao menos um tipo de lançamento.')
                try:
                    accounts.payment_methods.save({'name':data['name'],'kinds':data['kinds']},data['method_id'])
                except IntegrityError as error:
                    raise FinanceValidationError('Já existe um meio de pagamento com esse nome.') from error
                result = {}
            else:
                transfer = data['kind'] == 'transfer'
                if not transfer and data['kind'] not in ('income', 'expense'):
                    raise FinanceValidationError('Escolha receita ou despesa.')
                account_id = data['account_id']
                if type(account_id) is not int or not 1 <= account_id <= 2**63 - 1:
                    raise FinanceValidationError('Selecione uma conta válida.')
                lifecycle = EntryLifecycle(accounts)
                scoped_key = sha256(f'beta:{context.user_id}:{key}'.encode()).hexdigest()
                destination = data.get('destination_id')
                if transfer:
                    if destination is None:
                        raise FinanceValidationError(MISSING_DESTINATION, field='destination_id')
                    if destination == account_id:
                        raise FinanceValidationError(DIFFERENT_ACCOUNTS, field='destination_id')
                    if data.get('category_id') is not None or data.get('contact_id') is not None:
                        raise FinanceValidationError('Transferência não usa categoria ou contato.')
                    if db.execute('SELECT 1 FROM cards WHERE account_id IN (?,?)',
                                  (account_id, destination)).fetchone():
                        raise FinanceValidationError('Use o fluxo próprio para cartões.')
                elif destination is not None:
                    raise FinanceValidationError('Destino é exclusivo de transferências.')
                elif db.execute('SELECT 1 FROM cards WHERE account_id=?', (account_id,)).fetchone():
                    raise FinanceValidationError('Use o fluxo próprio para cartões.')
                if action == 'recurring':
                    first_paid = data.get('first_paid', False)
                    before = self._balances(db, (account_id, destination)) if first_paid else None
                    rule = dict(frequency=data['frequency'], interval=data['interval'],
                                count=data.get('count'), first_paid=first_paid)
                    recurrence = {k: v for k, v in data.items() if k not in ('show_in_statement', 'variable_amount')}
                    recurrence.update(recurrence=rule, source_id=account_id)
                    series = accounts.transfer_recurrences if transfer else accounts.recurrences
                    result = {'id': series.create(recurrence)}
                    if not transfer and ('show_in_statement' in data or 'variable_amount' in data):
                        from recurrence_settings import save as save_settings
                        save_settings(db, result['id'], data.get('show_in_statement', True), data.get('variable_amount', False))
                    if first_paid:
                        confirm_balance(before, self._balances(db, (account_id, destination)))
                elif action in ('edit-entry', 'edit-entry-with-attachments', 'realize-entry'):
                    result = self._edit_entry(db, lifecycle, data, scoped_key,
                                              realize=action == 'realize-entry', confirm_balance=confirm_balance)
                elif action in ('edit-occurrence', 'realize-occurrence'):
                    result = self._save_occurrence(db, accounts, data, scoped_key,
                                                   realize=action == 'realize-occurrence',
                                                   confirm_balance=confirm_balance)
                elif action == 'planned':
                    result = lifecycle.save(dict(data, request_key=scoped_key, state=1))
                elif transfer:
                    before = self._balances(db, (account_id,))
                    transfer_id = accounts.transfers.save(dict(data, source_id=account_id))
                    confirm_balance(before, self._balances(db, (account_id,)))
                    result = lifecycle.adopt(transfer_id=transfer_id)
                else:
                    before = self._balances(db, (account_id,)) if data['kind'] == 'expense' else None
                    movement = accounts.add_movement(data)
                    if before is not None:
                        confirm_balance(before, self._balances(db, (account_id,)))
                    result = lifecycle.adopt(movement_id=movement)
            if action == 'movement-with-attachment':
                try:
                    parent = Attachments.entry_parent(db,result['id'])
                    result = dict(result,attachment_id=Attachments.insert(db,parent,prepared_attachments[0]))
                except ValueError as error:
                    raise FinanceValidationError(str(error)) from error
            elif action == 'edit-entry-with-attachments':
                try:
                    parent = Attachments.entry_parent(db,result['id'])
                    attachments = Attachments(accounts)
                    for identity in removed_attachments:
                        attachments.remove_from_entry(result['id'],identity)
                    result = dict(result,attachment_ids=[attachments.insert(db,parent,value)
                                                        for value in prepared_attachments])
                except ValueError as error:
                    raise FinanceValidationError(str(error)) from error
            if remember_template:
                template = data
                if action == 'card-purchase-edit':
                    purchase = CardPurchases(accounts).get(result['purchase_id'])
                    cents = purchase.get('original_cents', purchase['entry']['cents'])
                    template = dict(data, card_id=purchase['card_id'], amount=f'{cents//100}.{cents%100:02d}')
                result=dict(result,template_id=EntryTemplates.capture(db,context.user_id,action,template,result))
            if action in ('movement','movement-with-attachment','edit-entry','edit-entry-with-attachments',
                          'realize-entry','edit-occurrence','realize-occurrence','ledger-bulk-state'):
                from account_dates import today_in_sao_paulo
                from investment_income_forecasts import reconcile
                reconcile(db,accounts,today_in_sao_paulo())
            goal_notices=BudgetNotices.collect(db,accounts,context.user_id,goal_before)
            if goal_notices:result=dict(result,goal_notices=goal_notices)
            db.execute('INSERT INTO beta_write_commands VALUES(?,?,?,?)',
                       (*request, payload_hash, json.dumps(result, ensure_ascii=False)))
            return result

    @staticmethod
    def _operation_receipt(db, result, prepared):
        # 1.0089 r9: comprovante da venda/resgate ou do provento, guardado no lançamento do Extrato.
        try:
            planned = db.execute('SELECT state FROM lifecycle_entries WHERE id=?', (result['entry_id'],)).fetchone()[0] == 1
            if planned:
                from investment_purchase_receipts import insert
                result['attachment_id'] = insert(db,result['entry_id'],prepared)
            else:
                result['attachment_id'] = Attachments.insert(db,Attachments.entry_parent(db,result['entry_id']),prepared)
        except ValueError as error:
            raise FinanceValidationError(str(error)) from error

    @staticmethod
    def prepare_attachments(action, data):
        removed = []
        if action=='edit-entry-with-attachments':
            changes = data['receipt_changes']
            if type(changes) is not dict or changes.keys() != {'add','remove'}:
                raise FinanceValidationError('Informe os comprovantes adicionados e removidos.')
            files, removed = changes['add'], changes['remove']
            if (type(files) is not list or len(files)>5 or type(removed) is not list or len(removed)>5
                    or not all(isinstance(value,str) and re.fullmatch(r'[0-9a-f]{32}',value) for value in removed)
                    or len(set(removed))!=len(removed) or not (files or removed)):
                raise FinanceValidationError('Confira a seleção de comprovantes.')
        elif action in ('movement-with-attachment','investment-fund-position','event-add','event-attachment','investment-disposal','investment-payout'):
            files = [data['attachment']]
        else:
            files = [{name:data[name] for name in ('name','content')}]
        if not all(type(file) is dict and file.keys()=={'name','content'} for file in files):
            raise FinanceValidationError('Informe o nome e o conteúdo do comprovante.')
        try:
            prepared = [Attachments.prepare(file) for file in files]
        except ValueError as error:
            raise FinanceValidationError(str(error)) from error
        if sum(len(file[3]) for file in prepared) > MAX_ATTACHMENT_BYTES:
            raise FinanceValidationError('Selecione até 2 MB de comprovantes por gravação.')
        return prepared,removed

    @staticmethod
    def _create_category_tree(db, accounts, data):
        def choose(identity, name, parent):
            if identity is None:
                return accounts.create_category(dict(name=name,kind=data['kind'],parent_id=parent))
            row = db.execute("SELECT c.name,CASE WHEN EXISTS(SELECT 1 FROM category_scopes s WHERE s.category_id=COALESCE(c.parent_id,c.id)) THEN 'both' ELSE c.kind END,c.parent_id,c.archived FROM categories c WHERE c.id=?",(identity,)).fetchone()
            if not row or row!=(name,data['kind'],parent,0):
                raise FinanceValidationError('O cadastro escolhido mudou. Confira a categoria e a subcategoria.', code='203')
            return identity

        name,child = data['name'],data['subcategory_name']
        if type(name) is not str or type(child) is not str:
            raise FinanceValidationError('Confira os nomes da categoria e da subcategoria.')
        name,child = name.strip(),child.strip()
        root_id,child_id = data.get('category_id'),data.get('subcategory_id')
        goals = data['goals']
        if not name or (child_id and not child) or (root_id and not child and goals==[]):
            raise FinanceValidationError('Informe uma categoria nova, uma subcategoria ou uma meta.')
        by_target = {}
        if type(goals) is not list or len(goals)>2:
            raise FinanceValidationError('Confira as metas da categoria e da subcategoria.')
        for goal in goals:
            if type(goal) is not dict or not {'target','year','amount','months','expected_schedule'} <= goal.keys() <= {'target','year','amount','months','expected_schedule','term_end','kind'}:
                raise FinanceValidationError('Confira os dados da meta.')
            target = goal['target']
            if target not in ('category','subcategory') or target in by_target or (target=='subcategory' and not child):
                raise FinanceValidationError('Escolha uma categoria ou subcategoria para cada meta.')
            if type(goal['year']) is not str or not re.fullmatch(r'[0-9]{4}',goal['year']):
                raise FinanceValidationError('Informe um ano válido para a meta.')
            by_target[target] = goal
        primary = choose(root_id,name,None)
        selected = choose(child_id,child,primary) if child else primary
        for key,identity,existing in [('subcategory',selected,child_id),('category',primary,root_id)]:
            goal = by_target.get(key)
            if goal is None:
                continue
            expected = goal['expected_schedule']
            if existing is None:
                expected = accounts.budgets.schedule(goal['year'],identity,goal.get('kind'))['signature']
            accounts.budgets.save(dict(category_id=identity,month=goal['year']+'-01',scope='seasonal',
                amount=goal['amount'],months=goal['months'],expected_schedule=expected,
                **{key:goal[key] for key in ('term_end','kind') if key in goal}))
        return dict(id=selected,category_id=primary,parent_id=primary if child else None,
                    name=child or name,kind=data['kind'])

    @classmethod
    def optional_ids(cls, action):
        if action in ('card-fixed-series-edit','card-fixed-series-edit-preview','card-fixed','card-fixed-preview','card-fixed-save','card-fixed-save-preview','card-recurring','card-recurring-preview','card-purchase-preview', 'card-purchases', 'card-purchase-edit', 'card-purchase-edit-preview'):
            return cls.CLASSIFICATIONS | {'member_id','first_installment'}
        if action in ('card-invoice-refund','card-invoice-refund-preview'):return {'category_id'}
        if action=='card-member-save':return {'member_id','holder_id'}
        if action in ('categories','category-edit'):
            return {'parent_id'}
        if action == 'category-tree':
            return {'category_id','subcategory_id'}
        if action in ('category-removal','category-removal-preview'):
            return {'target_category_id'}
        if action == 'recurring':
            return cls.CLASSIFICATIONS | {'destination_id', 'count'}
        if action in ('planned', 'movement', 'movement-with-attachment', 'edit-entry', 'edit-entry-with-attachments', 'realize-entry', 'edit-occurrence', 'realize-occurrence'):
            return cls.CLASSIFICATIONS | {'destination_id'}
        return frozenset()

    @staticmethod
    def _card_payload(accounts, data, key):
        payload = dict(data, command_key=key)
        due = payload.pop('opening_due')
        if due:
            try:
                debt = -accounts.parse_amount(payload['initial_balance'])
            except (ValueError, TypeError):
                raise FinanceValidationError(INVALID_AMOUNT, field='initial_balance') from None
            if debt <= 0:
                raise FinanceValidationError('Informe vencimento apenas para saldo inicial devedor.', field='opening_due')
            payload['opening_dues'] = [{'day':due, 'cents':debt}]
        return payload

    @staticmethod
    def _ledger_reversal_record(db, accounts, identity):
        if type(identity) is not int or not 0 < identity <= 2**63 - 1:
            raise FinanceValidationError('Escolha um estorno válido.')
        if db.execute('SELECT 1 FROM card_refunds WHERE reversal_id=?', (identity,)).fetchone():
            raise FinanceValidationError('Consulte ou cancele o estorno na tela do cartão.')
        return accounts.reversals.get(db, identity)

    @staticmethod
    def _ledger_reversal_accounts(db, accounts, reference):
        original = accounts.reversals.original(db, reference)
        ids = tuple(i for i in (original['account_id'],original['destination_id']) if i is not None)
        for identity in ids:
            if db.execute('SELECT 1 FROM cards WHERE account_id=?',(identity,)).fetchone():
                raise FinanceValidationError('Use a ação de estorno ou cancelamento na tela do cartão.')
        return ids

    @classmethod
    def _set_deleted_entry(cls, db, accounts, data, confirm_balance,*,track_balance=True,require_reason=True):
        identity, revision, deleted = data['entry_id'], data['expected_revision'], data['deleted']
        if (type(identity) is not int or not 1 <= identity <= 2**63 - 1
                or type(revision) is not int or not 0 <= revision <= 2**63 - 1
                or type(deleted) is not bool):
            raise FinanceValidationError('Dados de exclusão inválidos.')
        row = db.execute('''SELECT e.revision,e.deleted,e.realized_day,e.movement_id,e.transfer_id,
                   e.account_id,e.destination_id,m.deleted,t.deleted,e.state
            FROM lifecycle_entries e LEFT JOIN movements m ON m.id=e.movement_id
            LEFT JOIN transfers t ON t.id=e.transfer_id
            WHERE e.id=? AND e.state IN (0,1,2,3) AND ''' + cls.DELETABLE_ORIGIN,
                         (identity,)).fetchone()
        if not row:
            raise FinanceValidationError('Este lançamento precisa ser tratado na tela de origem. Confira se é cartão, estorno ou pagamento de fatura.')
        if row[0] != revision or bool(row[1]) == deleted:
            raise FinanceValidationError('A situação do lançamento mudou. Atualize a lista e confira antes de tentar novamente.',code='203')
        _, old_deleted, realized_day, movement_id, transfer_id, account_id, destination_id, m_deleted, t_deleted, state = row
        if not deleted:
            from investment_note_actions import reserved_entry
            if reserved_entry(db,identity):
                raise FinanceValidationError('Este lançamento foi retirado junto com a nota de corretagem.')
            from investment_settlement import table_exists
            if table_exists(db,'investment_income_forecasts') and db.execute(
                    'SELECT 1 FROM investment_income_forecasts WHERE original_entry=? AND current_entry<>original_entry',
                    (identity,)).fetchone():
                raise FinanceValidationError('O crédito já substituiu esta previsão de provento.')
            if table_exists(db,'investment_private_cash') and db.execute(
                    'SELECT 1 FROM investment_private_cash WHERE original_entry=? AND entry_id<>original_entry',
                    (identity,)).fetchone():
                raise FinanceValidationError('O crédito já substituiu esta previsão de renda fixa.')
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_operation_reversals'").fetchone() and db.execute(
                    "SELECT 1 FROM investment_operation_reversals WHERE entry_id=?",(identity,)).fetchone():
                raise FinanceValidationError('Este lançamento pertence a um investimento estornado.')
        if not deleted and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_entry_moves'").fetchone() and db.execute('SELECT 1 FROM card_entry_moves WHERE entry_id=?',(identity,)).fetchone():
            raise FinanceValidationError('Este lançamento foi movido para cartão. Consulte a compra na fatura.')
        reason=data.get('reason','')
        confirmation=data.get('confirm_reconciled',False)
        if type(confirmation) is not bool or not isinstance(reason,str) or len(reason.strip())>200:
            raise FinanceValidationError('Confirmação ou motivo inválidos.')
        if state==3 and (not deleted or confirmation is not True):
            raise FinanceValidationError('Lançamento conciliado: confirme a exclusão e o desfazimento da conciliação.')
        if state==3 and require_reason and len(reason.strip())<3:
            raise FinanceValidationError('Informe o motivo para excluir o lançamento conciliado em lote.')
        if realized_day is None:
            accounts.entry_lifecycle.change_deleted(dict(entry_id=identity, expected_revision=revision, deleted=deleted))
        else:
            physical = m_deleted if movement_id is not None else t_deleted
            if physical is None or bool(physical) != bool(old_deleted):
                raise ValueError('Estado físico divergente; preserve o histórico e revise o lançamento.')
            ids = (account_id, destination_id)
            before = cls._balances(db, ids) if track_balance else None
            if movement_id is not None:
                accounts.change_deleted(dict(movement_id=movement_id, deleted=deleted))
            else:
                accounts.transfers.change_deleted(dict(transfer_id=transfer_id, deleted=deleted))
            db.execute('UPDATE lifecycle_entries SET deleted=? WHERE id=?', (int(deleted), identity))
            if state==3 and require_reason:
                # Financial invalidation triggers remove the old reconciliation proof.
                # Keep the user's explicit reason in the immutable lifecycle audit.
                db.execute('UPDATE lifecycle_entries SET reason=? WHERE id=?',(reason.strip(),identity))
            if track_balance:confirm_balance(before, cls._balances(db, ids))
        final_revision = db.execute('SELECT revision FROM lifecycle_entries WHERE id=?', (identity,)).fetchone()[0]
        return {'id':identity, 'deleted':deleted, 'revision':final_revision}

    @classmethod
    def _save_occurrence(cls, db, accounts, data, key, *, realize, confirm_balance,track_balance=True):
        rid, number = data['recurrence_id'], data['number']
        if any(type(value) is not int or not 1 <= value <= 2**63 - 1 for value in (rid, number)):
            raise FinanceValidationError('Ocorrência inválida.')
        current = accounts.occurrence_lifecycle.peek(data['occurrence_kind'], rid, number)
        if not cls.editable_occurrence(db, current) or (realize and current['realized']):
            raise FinanceValidationError('Edite esta ocorrência pelo fluxo do seu estado atual.')
        if db.execute('SELECT 1 FROM cards WHERE account_id IN (?,?,?,?)',
                      (current['account_id'], current['destination_id'], data['account_id'],
                       data.get('destination_id'))).fetchone():
            raise FinanceValidationError('Use o fluxo próprio para cartões.')
        update = dict(data, request_key=key, state=current['state'], expected_day=data['day'], reason=current['reason'])
        for name in cls.CLASSIFICATIONS:
            update.setdefault(name, current[name])
        if not realize and not current['realized']:
            return accounts.occurrence_lifecycle.save(update)
        account_ids = (current['account_id'], current['destination_id'],
                       data['account_id'], data.get('destination_id'))
        before = cls._balances(db, account_ids) if track_balance else None
        edited_state=2 if realize else cls._edited_state(accounts,current,update)
        update.update(state=edited_state, expected_day=current['expected_day'], realized_day=data['day'],
                      confirm_realization=realize, confirm_financial_edit=not realize)
        if current['state']==3 and edited_state==2:
            update['reason']='Dados financeiros alterados. Confira novamente para conciliar.'
        result = accounts.occurrence_lifecycle.save(update, realization=realize)
        if realize and track_balance:
            confirm_balance(before, cls._balances(db, account_ids))
        return result

    @staticmethod
    def editable_occurrence(db, item):
        if item['deleted']:
            return False
        if not item['realized']:
            return item['state'] in (1,2) and item['occurrence']['active']
        return item['state'] in (2,3) and not db.execute('''SELECT 1 FROM reversals
            WHERE ? IN (movement_id,original_movement_id) OR ? IN (transfer_id,original_transfer_id)''',
            (item['movement_id'], item['transfer_id'])).fetchone()

    @staticmethod
    def _edited_state(accounts,previous,data):
        if previous['state']!=3:
            return previous['state']
        proof=dict(kind=data['kind'],account_id=data['account_id'],
                   destination_id=data.get('destination_id'),
                   cents=accounts.parse_amount(data['amount']),
                   payment_method_id=data.get('payment_method_id',previous['payment_method_id']),
                   realized_day=data['day'])
        return 2 if any(previous[name]!=value for name,value in proof.items()) else 3

    @classmethod
    def _edit_entry(cls, db, lifecycle, data, key, *, realize=False, confirm_balance, track_balance=True):
        entry_id = data['entry_id']
        if type(entry_id) is not int or not 1 <= entry_id <= 2**63 - 1:
            raise FinanceValidationError('Lançamento inválido.')
        transfer = data['kind'] == 'transfer'
        eligible = db.execute('''SELECT 1 FROM lifecycle_entries e
            LEFT JOIN movements m ON m.id=e.movement_id
            LEFT JOIN transfers t ON t.id=e.transfer_id
            WHERE e.id=? AND ((''' + cls.EDITABLE_ENTRY + ''') OR (? AND (''' + cls.EDITABLE_TRANSFER + ''')))
              AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (?,?))''',
            (entry_id, transfer, data['account_id'], data.get('destination_id'))).fetchone()
        if not eligible:
            raise FinanceValidationError('Este lançamento exige edição pelo fluxo específico.')
        previous = lifecycle.get(entry_id)
        if realize and previous['realized']:
            raise FinanceValidationError('Selecione um lançamento previsto para realizar.')
        realized = previous['realized']
        convert = transfer and previous['kind'] != 'transfer'
        return_to_plan = data.get('return_to_plan', False)
        accounts = (previous['account_id'], data['account_id'])
        if transfer:
            accounts += (previous['destination_id'], data['destination_id'])
        affects_balance = realized or realize
        before = cls._balances(db, accounts) if affects_balance and track_balance else None
        update = dict(data, request_key=key, state=2 if realize else 1 if return_to_plan else previous['state'],
                      expected_day=(previous['expected_day'] or data['day']) if realize else
                                   data['day'] if return_to_plan or not realized else previous['expected_day'],
                      realized_day=data['day'] if affects_balance and not return_to_plan else None,
                      confirm_realization=realize, confirm_financial_edit=realized,
                      reason='Lançamento devolvido a previsto na edição.' if return_to_plan else previous['reason'])
        for name in cls.CLASSIFICATIONS:
            update.setdefault(name, None if convert and name in ('category_id', 'contact_id') else previous[name])
        if previous['state']==3 and not return_to_plan:
            update['state']=cls._edited_state(lifecycle.accounts,previous,update)
            if update['state']==2:
                update['reason']='Dados financeiros alterados. Confira novamente para conciliar.'
        result = lifecycle.save(update, realization=realize, convert_to_transfer=convert, return_to_plan=return_to_plan)
        if affects_balance and track_balance:
            after = cls._balances(db, accounts)
            if realize or convert or return_to_plan:
                confirm_balance(before, after)
            # r71: saldo negativo na edição é aviso; quem decide salvar é o usuário.
        return result

    @staticmethod
    def account_stamp(identity, name, amount, day, kind, institution=None):
        parts = [identity, name, amount, day, kind]
        if institution:
            parts.append(institution)
        return sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()

    @classmethod
    def _edit_account(cls, db, accounts, data, confirm_balance):
        identity = data['account_id']
        if type(identity) is not int or not 1 <= identity <= 2**63 - 1:
            raise FinanceValidationError('Selecione uma conta válida.')
        row = db.execute('''SELECT name,cents,initial_day,account_type,ai.institution_code
            FROM accounts a LEFT JOIN account_institutions ai ON ai.account_id=a.id WHERE a.id=?
            AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)''', (identity,)).fetchone()
        if not row:
            raise FinanceValidationError('Conta não encontrada ou gerenciada pelo fluxo de cartões.')
        if data['expected_account'] != cls.account_stamp(identity, *row):
            raise FinanceValidationError('A conta mudou. Feche a edição e abra novamente para conferir.')
        day = accounts.valid_day(data['initial_day'])
        earliest = db.execute('''SELECT MIN(expected_day) FROM lifecycle_entries
            WHERE deleted=0 AND (account_id=? OR destination_id=?)''', (identity,identity)).fetchone()[0]
        if earliest and day > earliest:
            raise FinanceValidationError('A data inicial deve ser anterior ou igual ao primeiro lançamento previsto: '+'/'.join(reversed(earliest.split('-')))+'.', field='initial_day')
        payment_day = db.execute('''SELECT MIN(day) FROM card_payment_plans
            WHERE source_id=? AND payment_id IS NULL''', (identity,)).fetchone()[0]
        if payment_day and day > payment_day:
            formatted_day = '/'.join(reversed(payment_day.split('-')))
            raise FinanceValidationError(f'A data inicial deve ser anterior ou igual ao pagamento de fatura previsto em {formatted_day}.', field='initial_day')
        before = cls._balances(db, (identity,))
        try:
            accounts.edit_account(dict(data, account_type=accounts.validate_type(data['account_type'])))
        except IntegrityError as error:
            raise FinanceValidationError('Já existe uma conta com esse nome.') from error
        if 'institution_code' in data and data['institution_code'] != (row[-1] or ''):
            financial_institutions.link(db, identity, data['institution_code'])
        confirm_balance(before, cls._balances(db, (identity,)))
        return {'id':identity}

    def _confirm_balance(self, token, workspace, action, data, before, after, confirmation):
        warnings = BalanceSafety.warnings(before, after)
        # r71: saldo negativo é só aviso (o Extrato já o destaca em vermelho); nunca trava a gravação do usuário.
        # A confirmação assinada abaixo dependia do corpo idêntico e, em lote ou na segunda tentativa, não fechava.
        if not warnings or True:
            return
        body = json.dumps(['beta-negative-balance',self.finance.identity.token_digest(token),
                           workspace,action,data,before,warnings], sort_keys=True, ensure_ascii=False).encode()
        expected = hmac_new(self.finance.identity.keys(), body, sha256).hexdigest()
        if not compare_digest(confirmation, expected):
            raise BalanceConfirmationRequired(warnings, expected)

    @staticmethod
    def _balances(db, account_ids):
        identities = tuple(dict.fromkeys(identity for identity in account_ids if identity is not None))
        if not identities:
            return {}
        placeholders = ','.join('?' for _ in identities)
        accounts = db.execute(f'''SELECT id,name,cents,initial_day FROM accounts
            WHERE id IN ({placeholders})''', identities).fetchall()
        result = {identity: dict(name=name, current=initial, daily={day:initial} if day else {})
                  for identity,name,initial,day in accounts}
        for identity, day, cents in db.execute(f'''SELECT a.id,m.day,SUM(m.cents)
                FROM accounts a JOIN movements m ON m.account_id=a.id
                WHERE a.id IN ({placeholders}) AND m.deleted=0
                GROUP BY a.id,m.day ORDER BY a.id,m.day''', identities):
            balance = result[identity]
            balance['current'] += cents
            if balance['daily']:
                balance['daily'][day] = balance['current']
        return result

