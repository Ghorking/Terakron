"""Read-only data for the analytical dashboard."""
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction

from budgets import Budgets
from card_fixed_series import CardFixedSeries
from card_invoices import CardInvoices
from card_schedule import CardSchedule
from investment_valuation import monthly_balance_sheet


def checked_span(start, end):
    span = (end - start).days + 1
    if not 1 <= span <= 366 or start.year < 1902 or end.year > 9998:
        raise ValueError('Escolha um período em ordem com até 366 dias.')
    return span


def recent_movements(db, start, end, *, account=None, card=None, category=None, subcategory=None, contact=None):
    checked_span(start, end)
    return [dict(day=day, account=account_id, cents=cents, description=text) for day, account_id, cents, text in db.execute('''
        SELECT m.day,m.account_id,m.cents,m.description
        FROM movements m
        LEFT JOIN cards card ON card.account_id=m.account_id
        LEFT JOIN reversals reversal ON reversal.movement_id=m.id
        LEFT JOIN movements original ON original.id=reversal.original_movement_id
        LEFT JOIN categories c ON c.id=COALESCE(reversal.category_id,m.category_id)
        WHERE m.deleted=0 AND m.day BETWEEN :start AND :end
        AND ((:card IS NULL AND card.id IS NULL) OR (card.id=:card AND m.transfer_id IS NULL))
        AND (:account IS NULL OR (CASE WHEN card.id IS NULL THEN m.account_id ELSE card.payment_account_id END)=:account)
        AND (:category IS NULL OR COALESCE(c.parent_id,c.id,0)=:category)
        AND (:subcategory IS NULL OR COALESCE(CASE WHEN c.parent_id IS NOT NULL THEN c.id END,0)=:subcategory)
        AND (:contact IS NULL OR COALESCE(m.contact_id,original.contact_id,0)=:contact)
        ORDER BY m.day DESC,m.id DESC LIMIT 5
        ''', dict(start=start.isoformat(), end=end.isoformat(), account=account, card=card,
                  category=category, subcategory=subcategory, contact=contact))]


def report(db, actor, start, end, today, recurring_rows, invoice_forecasts):
    span = checked_span(start, end)
    previous = start - timedelta(days=span)
    next_day = (end + timedelta(days=1)).isoformat()
    first, last = start.isoformat(), end.isoformat()
    params = dict(start=previous.isoformat(), end=last)
    accounts = [dict(id=i, name=name, initial_day=initial) for i,name,initial in db.execute(
        '''SELECT a.id,a.name,a.initial_day FROM accounts a WHERE NOT EXISTS(
            SELECT 1 FROM cards c WHERE c.account_id=a.id) ORDER BY a.name,a.id''')]
    account_ids = {account['id'] for account in accounts}
    cards = [dict(id=i, name=name, payment_account=source, ledger_account=ledger) for i,name,source,ledger in db.execute(
        '''SELECT c.id,a.name,c.payment_account_id,c.account_id FROM cards c
           JOIN accounts a ON a.id=c.account_id ORDER BY a.name,c.id''')]
    by_card_account = {card['ledger_account']:card for card in cards}
    categories = {i:dict(id=i,name=name,parent=parent,kind=kind) for i,name,parent,kind in db.execute(
        'SELECT id,name,parent_id,kind FROM categories ORDER BY name,id')}
    from category_scope import CategoryScope
    shared=CategoryScope.shared_ids(db)
    for item in categories.values():
        item['kinds']=['income','expense'] if (item['parent'] or item['id']) in shared else [item['kind']]
    expense_targets=defaultdict(Fraction)
    investment_accounts = {i for i, in db.execute(
        f'SELECT id FROM accounts WHERE account_type IN {Budgets.INVESTMENT_ACCOUNTS}')}
    contacts = [dict(id=i,name=name) for i,name in db.execute('SELECT id,name FROM contacts ORDER BY name,id')]
    opening = dict(db.execute('''SELECT a.id, (CASE WHEN a.initial_day<:start THEN a.cents ELSE 0 END)
        + COALESCE((SELECT sum(m.cents) FROM movements m WHERE m.account_id=a.id AND m.deleted=0 AND m.day<:start),0)
        FROM accounts a WHERE NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=a.id)''',dict(start=first)))
    cash = [dict(day=day,account=account,cents=cents,state='actual') for day,account,cents in db.execute(
        '''SELECT day,account,sum(cents) FROM (
            SELECT day,account_id AS account,cents FROM movements WHERE deleted=0 AND day>=? AND day<?
            UNION ALL SELECT initial_day,id,cents FROM accounts WHERE initial_day>=? AND initial_day<?
        ) GROUP BY day,account ORDER BY day''',(first,next_day,first,next_day)) if account in account_ids]
    recent = [dict(day=day,account=account,cents=cents,description=text) for day,account,cents,text in db.execute(
        '''SELECT m.day,m.account_id,m.cents,m.description FROM movements m
           WHERE m.deleted=0 AND m.day>=? AND m.day<? AND NOT EXISTS(
             SELECT 1 FROM cards WHERE account_id=m.account_id)
           ORDER BY m.day DESC,m.id DESC LIMIT 5''',(first,next_day))]
    economic = []
    def add(day, cents, kind, category, contact, account, state, description=''):
        card = by_card_account.get(account)
        selected = categories.get(category)
        parent = selected['parent'] if selected else None
        economic.append(dict(day=day,cents=cents,kind=kind,category=parent or category,
            subcategory=category if parent else None,contact=contact,account=card['payment_account'] if card else account,
            card=card['id'] if card else None,state=state,description=description,
            budget_eligible=account not in investment_accounts))

    # Use the same competency, reversal and transfer rules as Orçamento.
    for day,kind,cents,category,contact,account in db.execute(Budgets._contributions(db)+'''
        SELECT b.day,b.kind,sum(b.cents),b.category_id,COALESCE(e.contact_id,m.contact_id,r.contact_id),b.account_id
        FROM contributions b
        LEFT JOIN movements m ON m.id=b.id AND (b.source='movement' OR b.source='card_credit' AND b.part=0)
        LEFT JOIN card_purchases p ON p.id=b.id AND b.source='installment'
        LEFT JOIN lifecycle_entries e ON e.id=p.entry_id
        LEFT JOIN reversals rv ON rv.id=b.id AND (b.source='reversal' OR b.source='card_credit' AND b.part>0)
        LEFT JOIN movements r ON r.id=rv.original_movement_id
        GROUP BY b.day,b.kind,b.category_id,COALESCE(e.contact_id,m.contact_id,r.contact_id),b.account_id
        ORDER BY b.day''',params):
        add(day,cents if kind=='income' else -cents,kind,category,contact,account,'actual')
    for due,cents,category,contact,account in db.execute('''SELECT i.due,i.cents,e.category_id,e.contact_id,e.account_id
        FROM '''+CardSchedule.sql(db)+''' i JOIN card_purchases p ON p.id=i.purchase_id
        JOIN lifecycle_entries e ON e.id=p.entry_id WHERE e.deleted=0 AND e.state IN (1,2)
        AND e.realized_day IS NULL AND i.due BETWEEN ? AND ?''',(params['start'],last)):
        add(due,-cents,'expense',category,contact,account,'planned')

    planned = []
    for day,kind,cents,category,contact,account,destination,description in db.execute('''
        SELECT e.expected_day,e.kind,e.cents,e.category_id,e.contact_id,e.account_id,e.destination_id,e.description
        FROM lifecycle_entries e WHERE e.expected_day BETWEEN ? AND ? AND e.state IN (1,2)
        AND e.realized_day IS NULL AND e.deleted=0
        AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id IN (e.account_id,e.destination_id))
        AND NOT EXISTS(SELECT 1 FROM lifecycle_occurrences o WHERE o.entry_id=e.id)
        ''',(params['start'],last)):
        if kind=='transfer':
            planned.extend([dict(day=day,account=account,cents=-cents,state='planned'),
                            dict(day=day,account=destination,cents=cents,state='planned')])
        else:
            signed = -cents if kind=='expense' else cents
            add(day,signed,kind,category,contact,account,'planned',description)
            planned.append(dict(day=day,account=account,cents=signed,state='planned'))
    targets=defaultdict(Fraction)
    month=previous.replace(day=1)
    while month<=end:
        days=monthrange(month.year,month.month)[1]
        following=month+timedelta(days=days)
        virtual_from, virtual_to=max(month,previous).isoformat(),min(end+timedelta(days=1),following).isoformat()
        for card in cards:
            for item in CardFixedSeries.virtual(db,card['id'],virtual_from,virtual_to):
                add(item['due'],item['cents'],'expense',item.get('category_id'),item.get('contact_id'),
                    card['ledger_account'],'planned',item['description'])
        for item in recurring_rows(db,actor,month.isoformat()[:7],None):
            if not params['start']<=item['day']<=last:
                continue
            planned.append(dict(day=item['day'],account=item['account_id'],cents=item['cents'],state='planned'))
            if not item['is_transfer']:
                add(item['day'],item['cents'],'income' if item['cents']>0 else 'expense',item.get('category_id'),
                    item.get('contact_id'),item['account_id'],'planned',item['description'])
        if following>start:
            fraction=Fraction((min(end+timedelta(days=1),following)-max(start,month)).days,days)
            key=month.isoformat()[:7]
            month_targets=Budgets._default_targets(db,key)|Budgets._effective_monthly_targets(db,key)
            from budget_natures import BudgetNatures
            expense_month={i:v for i,v in month_targets.items() if categories.get(i,{}).get('kind')=='expense'}
            alternate=BudgetNatures.targets(db,key,'forward')|BudgetNatures.targets(db,key,'seasonal')|BudgetNatures.targets(db,key,'month')
            expense_month.update({i:v for (i,k),v in alternate.items() if k=='expense'})
            expense_children=defaultdict(int)
            for identity,value in expense_month.items():
                parent=categories.get(identity,{}).get('parent')
                if parent:
                    expense_targets[identity]+=value*fraction
                    expense_children[parent]+=value
            for identity in set(expense_month)|expense_children.keys():
                if categories.get(identity,{}).get('parent') is None:
                    expense_targets[identity]+=max(expense_month.get(identity,0),expense_children[identity])*fraction
            children=defaultdict(int)
            for identity,value in month_targets.items():
                parent=categories.get(identity,{}).get('parent')
                if parent:
                    targets[identity]+=value*fraction
                    children[parent]+=value
            for identity in set(month_targets)|children.keys():
                if categories.get(identity,{}).get('parent') is None:
                    targets[identity]+=max(month_targets.get(identity,0),children[identity])*fraction
        month=following
    invoices=invoice_forecasts(db,first,next_day,None)
    cash.extend(row for row in planned if row['day']>=first)
    cash.extend(dict(day=row['day'],account=row['account_id'],cents=row['cents'],state='planned') for row in invoices)
    agenda=[dict(day=row['day'], account=row['account_id'], card=row['card_id'], cents=row['cents'], description=row['description'])
            for row in invoices]
    for card in cards:
        invoice=CardInvoices.for_month(db,card['id'],last[:7])
        card.update(limit=invoice['limit_cents'],available=invoice['available_limit_cents'],
                    invoices=[dict(due=row['due'],confirmed=row['remaining_cents'],planned=row['planned_cents'])
                              for row in invoice['invoices']])
    cutoff = min(end,today)
    wealth=monthly_balance_sheet(db,cutoff.isoformat()[:7],cutoff)
    return dict(today=today.isoformat(),start=first,end=last,previous=params['start'],
                accounts=accounts,cards=cards,categories=list(categories.values()),contacts=contacts,
                opening=opening,cash=cash,economic=economic,recent=recent,agenda=agenda,
                targets={identity:int(value+Fraction(1,2)) for identity,value in targets.items()},
                expense_targets={identity:int(value+Fraction(1,2)) for identity,value in expense_targets.items()},wealth=wealth)
