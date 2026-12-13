
from finance_validation import FinanceValidationError
from card_schedule import CardSchedule
from datetime import date
from card_calendar import anchored_month
from account_dates import today_in_sao_paulo
"""Consulta de faturas; não fecha, paga ou concilia por passagem de data."""


class CardInvoices:
    def __init__(self,accounts):self.accounts=accounts

    @staticmethod
    def update_totals(row):
        charges = row['opening_cents'] + row['purchase_cents']
        row['total_cents'] = charges - row['credit_cents'] - row['settlement_credit_cents']
        row['remaining_cents'] = row['total_cents'] - row['paid_cents']
        if row['paid_cents']:
            row['payment_status'] = 'paid' if row['remaining_cents'] <= 0 else 'partial'
        elif charges > 0 and row['remaining_cents'] <= 0:
            row['payment_status'] = 'settled_by_credit'
        else:
            row['payment_status'] = 'unpaid'

    @staticmethod
    def build(db,card_id,start=None,end=None,virtual_rows=None,virtual_period=None):
        own=not db.in_transaction
        if own:db.execute('BEGIN')
        try:return CardInvoices._build(db,card_id,start,end,virtual_rows,virtual_period)
        finally:
            if own:db.rollback()

    @staticmethod
    def for_month(db,card_id,month):
        first=date.fromisoformat(month+'-01')
        if first.year==date.max.year and first.month==12:
            return CardInvoices.build(db,card_id)
        following=anchored_month(first,1,1)
        return CardInvoices.build(db,card_id,first.isoformat(),following.isoformat())

    @staticmethod
    def _build(db,card_id,start=None,end=None,virtual_rows=None,virtual_period=None):
        if type(card_id) is not int or not 1<=card_id<=2**63-1:raise FinanceValidationError('Cartão inválido.')
        card=db.execute('''SELECT c.account_id,CASE WHEN u.card_id IS NULL THEN c.payment_account_id END,
            c.limit_cents,a.name,a.active,a.cents,
            a.cents+COALESCE((SELECT sum(cents) FROM movements WHERE account_id=a.id AND deleted=0),0)
            FROM cards c JOIN accounts a ON a.id=c.account_id
            LEFT JOIN card_payment_account_opt_out u ON u.card_id=c.id WHERE c.id=?''',(card_id,)).fetchone()
        if not card:raise FinanceValidationError('Cartão não encontrado.')
        rows={}
        def add(due,field,cents):
            row=rows.setdefault(due,dict(due=due,opening_cents=0,purchase_cents=0,planned_cents=0,paid_cents=0,credit_cents=0,settlement_credit_cents=0))
            row[field]+=cents
        for due,cents in db.execute('SELECT day,cents FROM card_opening_dues WHERE card_id=?',(card_id,)):add(due,'opening_cents',cents)
        opening_allocated=sum(r['opening_cents'] for r in rows.values())
        unallocated=max(0,-card[5])-opening_allocated
        if unallocated:add(None,'opening_cents',unallocated)
        if card[5]>0:add(None,'settlement_credit_cents',card[5])
        schedule=CardSchedule.sql(db)
        for due,cents,realized in db.execute('''SELECT i.due,SUM(i.cents),e.realized_day IS NOT NULL AS realized FROM '''+schedule+''' i
            JOIN card_purchases p ON p.id=i.purchase_id JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.card_id=? AND e.deleted=0 AND (? IS NULL OR i.due>=?) AND (? IS NULL OR i.due<?)
            GROUP BY i.due,realized ORDER BY i.due,realized''',(card_id,start,start,end,end)):
            add(due,'purchase_cents' if realized else 'planned_cents',cents)
        from card_fixed_series import CardFixedSeries
        horizon_start=virtual_period[0] if virtual_period else start or today_in_sao_paulo().replace(day=1).isoformat()
        horizon_end=virtual_period[1] if virtual_period else end or anchored_month(date.fromisoformat(horizon_start),12,1).isoformat()
        fixed=CardFixedSeries.forecasts(db,card_id,horizon_start,horizon_end) if virtual_rows is None else virtual_rows
        for item in fixed:add(item['due'],'planned_cents',-item['cents'])
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_payments'").fetchone():
            for due,cents in db.execute('''SELECT p.invoice_due,sum(p.cents) FROM card_payments p
                WHERE p.card_id=? AND (? IS NULL OR p.invoice_due>=?) AND (? IS NULL OR p.invoice_due<?) AND NOT EXISTS(SELECT 1 FROM card_payment_cancellations x WHERE x.payment_id=p.id)
                GROUP BY p.invoice_due''',(card_id,start,start,end,end)):add(due,'paid_cents',cents)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_refunds'").fetchone():
            for due,cents in db.execute('''SELECT a.due,sum(a.cents) FROM card_refund_allocations a
                JOIN card_refunds f ON f.reversal_id=a.reversal_id JOIN card_purchases p ON p.id=f.purchase_id
                WHERE p.card_id=? AND (? IS NULL OR a.due>=?) AND (? IS NULL OR a.due<?) AND NOT EXISTS(SELECT 1 FROM reversal_cancellations x WHERE x.reversal_id=f.reversal_id)
                GROUP BY a.due''',(card_id,start,start,end,end)):add(due,'credit_cents',cents)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_invoice_refunds'").fetchone():
            for due,cents in db.execute('''SELECT r.invoice_due,sum(m.cents) FROM card_invoice_refunds r
                JOIN movements m ON m.id=r.movement_id
                WHERE r.card_id=? AND m.deleted=0 AND (? IS NULL OR r.invoice_due>=?)
                AND (? IS NULL OR r.invoice_due<?) GROUP BY r.invoice_due''',(card_id,start,start,end,end)):
                add(due,'credit_cents',cents)
        applications=[]
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_credit_applications'").fetchone():
            for identity,source,target,cents,reason,canceled in db.execute("""SELECT a.id,a.source_due,a.target_due,a.cents,a.reason,
                EXISTS(SELECT 1 FROM card_credit_cancellations x WHERE x.application_id=a.id) FROM card_credit_applications a WHERE a.card_id=? ORDER BY a.id""",(card_id,)):
                if not canceled:add(source,'settlement_credit_cents',-cents);add(target,'settlement_credit_cents',cents)
                applications.append(dict(id=identity,source_due=source,target_due=target,cents=cents,reason=reason,canceled=bool(canceled)))
        result=[]
        has_payment_plans = db.execute("SELECT 1 FROM sqlite_master WHERE name='card_payment_plans'").fetchone()
        plans = {}
        if has_payment_plans:
            plan_query = '''SELECT invoice_due,id,source_id,day,cents
                FROM card_payment_plans WHERE card_id=? AND payment_id IS NULL AND superseded=0'''
            plan_args = [card_id]
            if start is not None:
                plan_query += ' AND invoice_due>=?'
                plan_args.append(start)
            if end is not None:
                plan_query += ' AND invoice_due<?'
                plan_args.append(end)
            plan_query += ' ORDER BY invoice_due'
            for due, identity, source, day, cents in db.execute(plan_query,plan_args):
                plans[due] = dict(id=identity,source_id=source,day=day,cents=cents)
        for due,row in sorted(rows.items(),key=lambda item:item[0] or ''):
            if start is not None and (due is None or due<start):continue
            if end is not None and (due is None or due>=end):continue
            CardInvoices.update_totals(row)
            if due in plans:
                row['payment_plan'] = plans[due]
            result.append(row)
        from card_closing import CardClosing
        CardClosing.annotate(db,card_id,result)
        return dict(card_id=card_id,account_id=card[0],payment_account_id=card[1],limit_cents=card[2],name=card[3],
            active=bool(card[4]),balance_cents=card[6],debt_cents=max(0,-card[6]),credit_cents=max(0,card[6]),
            available_limit_cents=card[2]+card[6],fixed_projection_start=horizon_start,fixed_projection_end=horizon_end,unallocated_opening_cents=unallocated,invoices=result,credit_applications=applications)

    def report(self,card_id):
        with self.accounts.connect() as db:return self.build(db,card_id)
