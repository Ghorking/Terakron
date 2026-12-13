"""Histórico local transacional sem credenciais ou conteúdo de documentos."""
import json
from contextlib import contextmanager


class AuditTrail:
    TABLES={
        'card_fixed_revisions':('id','series_id','from_number','start','frequency','interval','template'),
        'card_fixed_rules':('series_id','from_number','revision_id'),
        'card_fixed_series':('id','card_id','start','frequency','interval','template'),
        'card_fixed_instances':('series_id','number','purchase_id'),
        'card_fixed_omissions':('series_id','number','reason'),
        'card_recurring_series':('id','card_id','start','frequency','interval','count'),
        'card_recurring_purchases':('series_id','number','purchase_id'),
        'card_purchase_terms':('purchase_id','first_number','total_count','original_cents','invoice_month'),
        'card_members':('id','card_id','name','kind','holder_id','active','revision'),
        'card_purchase_members':('purchase_id','member_id'),
        'card_invoice_events':('id','card_id','due','state','components','reason','actor','created_at'),
        'card_edit_versions':('id','purchase_id','revision','installments','before_json','after_json','created_at'),
        'card_edit_installments':('edit_id','purchase_id','number','cents','closing','due'),
        'card_credit_applications':('id','card_id','source_due','target_due','cents','reason','actor','created_at'),
        'card_credit_cancellations':('application_id','reason','actor','created_at'),
        'card_plan_cancellations':('purchase_id','reason','actor','created_at'),
        'card_refunds':('reversal_id','purchase_id','mode'),
        'card_refund_allocations':('reversal_id','number','cents','due'),
        'card_payments':('id','card_id','entry_id','transfer_id','invoice_due','cents','day'),
        'card_payment_plans':('id','card_id','invoice_due','source_id','day','cents','payment_id','superseded'),
        'investment_note_corrections':('note_id','action','day','number','entries','reason'),
        'investment_notes':('id','account_id','broker','number','trading_day','settlement_day','net_cents','fees_cents','withholding_cents'),
        'investment_note_settlements':('note_id','account_id','entry_id'),
        'investment_fund_debits':('account','asset','day','entry_id'),
        'investment_disposals':('id','account','asset','cash_account','operation','day','settlement_day','quantity','cents','entry_id'),
        'investment_payouts':('entry_id','asset','cash_account','payout_type','day','settlement_day','cents','receipt'),
        'investment_income_forecasts':('asset','cash_account','payout_type','payment','record_dates',
                                       'original_entry','current_entry','gross_cents'),
        'investment_private_cash':('asset','cash_account','kind','payment','cents','original_entry','entry_id'),
        'investment_operation_changes':('id','entry_id','action','day','reason','previous','updated','cash_effect','actor'),
        'card_payment_cancellations':('payment_id','reason','actor','created_at'),
        'card_realizations':('purchase_id','movement_id','day'),
        'card_realized_installments':('purchase_id','number','cents','closing','due'),
        'card_purchases':('id','card_id','entry_id','installments'),
        'card_installments':('purchase_id','number','cents','closing','due'),
        'card_opening_dues':('card_id','day','cents'),
        'card_payment_account_opt_out':('card_id',),
        'cards':('id','account_id','payment_account_id','limit_cents','closing_day','due_day','closing_policy'),
        'reversals':('id','original_reference','original_movement_id','original_transfer_id','entry_id','movement_id','transfer_id','cents','economic_kind','category_id','day','reason'),
        'reversal_cancellations':('reversal_id','reason','actor','created_at'),
        'recurrence_programming':('recurrence_id','revision','rules','frozen_dates'),
        'transfer_recurrence_programming':('recurrence_id','revision','rules','frozen_dates'),
        'lifecycle_occurrences':('entry_id','recurrence_id','transfer_recurrence_id','number'),
        'lifecycle_entries':('id','state','kind','account_id','destination_id','description','cents','category_id','contact_id','payment_method_id','expected_day','realized_day','reconciled_day','movement_id','transfer_id','revision','reason','deleted'),
        'recurrence_dates':('recurrence_id','number','due'),
        'transfer_recurrence_dates':('recurrence_id','number','due'),
        'accounts':('id','name','cents','initial_day','account_type','active'),
        'movements':('id','account_id','description','day','cents','category_id','contact_id','payment_method_id','deleted','transfer_id','recurrence_id','occurrence_number'),
        'transfers':('id','source_id','destination_id','description','day','cents','payment_method_id','deleted','transfer_recurrence_id','occurrence_number'),
        'categories':('id','name','kind','parent_id','archived'),
        'category_scopes':('category_id','scope'),
        'budget_nature_targets':('category_id','kind','scope','month','cents'),
        'budgets':('month','category_id','cents'),
        'budget_defaults':('month','category_id','cents'),
        'budget_terms':('category_id','kind','month','end_year','mask','cents'),
        'budget_schedules':('month','category_id','cents'),
        'recurrences':('id','account_id','description','start','kind','cents','category_id','payment_method_id','contact_id','frequency','interval','count','active'),
        'transfer_recurrences':('id','source_id','destination_id','description','start','cents','payment_method_id','frequency','interval','count','active'),
        'recurrence_revisions':('recurrence_id','from_number','effective_day','account_id','description','kind','cents','category_id','payment_method_id','contact_id'),
        'transfer_recurrence_revisions':('recurrence_id','from_number','effective_day','source_id','destination_id','description','cents','payment_method_id'),
        'recurrence_cancellations':('recurrence_id','number','canceled'),
        'transfer_recurrence_cancellations':('recurrence_id','number','canceled'),
        'contacts':('id','name','archived'),
        'payment_methods':('id','name','archived'),
        'payment_method_kinds':('method_id','kind'),
        'account_types':('id','name'),
        'archived_account_types':('type_id',),
        'attachments':('id','movement_id','transfer_id','mime','size','deleted'),
    }

    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def register(db,context):
        db.create_function('card_fixed_write_series',0,lambda:int(getattr(context,'card_fixed_write_series',0)))
        db.create_function('card_purchase_edit_entry',0,lambda: int(getattr(context,'card_purchase_edit_entry',0)))
        db.create_function('card_purchase_edit_movement',0,lambda: int(getattr(context,'card_purchase_edit_movement',0)))
        db.create_function('card_edit_id',0,lambda: int(getattr(context,'card_edit_id',0)))
        db.create_function('card_delete_entry',0,lambda: int(getattr(context,'card_delete_entry',0)))
        db.create_function('card_delete_movement',0,lambda: int(getattr(context,'card_delete_movement',0)))
        db.create_function('card_cancel_entry',0,lambda: int(getattr(context,'card_cancel_entry',0)))
        db.create_function('card_refund_movement',0,lambda: int(getattr(context,'card_refund_movement',0)))
        db.create_function('card_payment_card',0,lambda: int(getattr(context,'card_payment_card',0)))
        db.create_function('card_payment_transfer',0,lambda: int(getattr(context,'card_payment_transfer',0)))
        db.create_function('card_realize_entry',0,lambda: int(getattr(context,'card_realize_entry',0)))
        db.create_function('card_purchase_write',0,lambda: int(bool(getattr(context,'card_purchase_write',False))))
        db.create_function('audit_actor',0,lambda:getattr(context,'audit_actor','system'))
        db.create_function('audit_action',0,lambda:getattr(context,'audit_action','internal'))

    @classmethod
    def remove(cls,db):
        # Migrações estruturais instalam novamente os gatilhos após concluir.
        for table in cls.TABLES:
            for event in ('insert','update','delete'):
                db.execute('DROP TRIGGER IF EXISTS "audit_'+table+'_'+event+'"')

    @classmethod
    def installed(cls, db, table):
        names = tuple(f'audit_{table}_{event}' for event in ('insert','update','delete'))
        return db.execute("""SELECT COUNT(*) FROM sqlite_master
            WHERE type='trigger' AND tbl_name=? AND name IN (?,?,?)""", (table,*names)).fetchone()[0] == len(names)

    @classmethod
    def install(cls,db,*,tables=None):
        db.execute("CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),actor TEXT NOT NULL,action TEXT NOT NULL,entity TEXT NOT NULL,operation TEXT NOT NULL,before_data TEXT,after_data TEXT)")
        for table in cls.TABLES if tables is None else tables:
            configured=cls.TABLES[table]
            present={r[1] for r in db.execute('PRAGMA table_info("'+table+'")')}
            columns=[c for c in configured if c in present]
            if not columns:continue
            def record(prefix):return 'json_object('+','.join("'"+c+"',"+prefix+'."'+c+'"' for c in columns)+')'
            for event in ('INSERT','UPDATE','DELETE'):
                before='NULL' if event=='INSERT' else record('OLD')
                after='NULL' if event=='DELETE' else record('NEW')
                condition=' WHEN '+ ' OR '.join('OLD."'+c+'" IS NOT NEW."'+c+'"' for c in columns) if event=='UPDATE' else ''
                db.execute('CREATE TRIGGER IF NOT EXISTS "audit_'+table+'_'+event.lower()+'" AFTER '+event+' ON "'+table+'"'+condition+' BEGIN INSERT INTO audit_log(actor,action,entity,operation,before_data,after_data) VALUES(audit_actor(),audit_action(),\''+table+'\',\''+event.lower()+'\','+before+','+after+'); END')

    @contextmanager
    def context(self,actor,action):
        state=self.accounts._context
        old=(getattr(state,'audit_actor','system'),getattr(state,'audit_action','internal'))
        state.audit_actor,state.audit_action=actor,action
        try:yield
        finally:state.audit_actor,state.audit_action=old

    def list(self,before=None,limit=50):
        if before is not None and (type(before) is not int or before<1):raise ValueError('Página inválida.')
        if type(limit) is not int or not 1<=limit<=100:raise ValueError('Limite inválido.')
        query = 'SELECT id,created_at,actor,action,entity,operation,before_data,after_data FROM audit_log'
        parameters = (limit+1,)
        if before is not None:
            query += ' WHERE id<?'
            parameters = (before,*parameters)
        with self.accounts.connect() as db:
            rows=db.execute(query+' ORDER BY id DESC LIMIT ?',parameters).fetchall()
        return dict(rows=[dict(id=r[0],created_at=r[1],actor=r[2],action=r[3],entity=r[4],operation=r[5],before=json.loads(r[6]) if r[6] else None,after=json.loads(r[7]) if r[7] else None) for r in rows[:limit]],next_before=rows[limit-1][0] if len(rows)>limit else None)
