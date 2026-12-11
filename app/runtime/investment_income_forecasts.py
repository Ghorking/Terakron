"""Book announced payouts from positions at the close of the entitlement day."""

from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP, localcontext
from hashlib import sha256

from audit_trail import AuditTrail
from fund_settlement import available_conditions
from investment_disposals import payout_condition
from investment_income_calendar import instruments
from investment_income_discovery import bank_matches
from investment_payouts import KINDS, store_payout
from investment_settlement import table_exists
from investment_valuation import position_events


def positions(db, asset, cutoff):
    quantities = defaultdict(Decimal)
    events, _, _ = position_events(db, cutoff, asset_id=asset)
    for _, rank, account, _, quantity, *_ in events:
        units = Decimal(quantity)
        quantities[account] = units if rank==1 else quantities[account]+units
    return quantities


def sync(db, accounts, events, today):
    if not events:
        return []
    names = instruments(db)
    cash_accounts = dict(db.execute('''SELECT id,name FROM accounts WHERE active=1
        AND account_type IN ('checking','brokerage','investment')'''))
    booked = table_exists(db, 'investment_income_forecasts')
    groups = defaultdict(list)
    for event in sorted(events):
        asset,kind,cutoff,payment,unit = event
        if asset in names and payment>today:
            groups[asset,kind,payment].append((cutoff,unit,events[event]))
    snapshots = {}
    result = []
    with localcontext() as context:
        context.prec = 60
        for (asset,kind,payment), notices in groups.items():
            closed = notices[-1][0]<today
            totals = defaultdict(Decimal)
            for cutoff,unit,_ in notices:
                key = asset,min(cutoff,today).isoformat()
                if key not in snapshots:
                    snapshots[key] = positions(db, *key)
                for account,quantity in snapshots[key].items():
                    if account in cash_accounts and quantity>0:
                        totals[account] += unit*quantity
            for account,total in sorted(totals.items()):
                cents = int((total*100).to_integral_value(rounding=ROUND_HALF_UP))
                if not 0<cents<=10**12:
                    continue
                dates = ','.join(sorted({cutoff.isoformat() for cutoff,_,_ in notices}))
                local_source = next((origin for _,_,origin in notices if origin),None)
                item = dict(asset=asset, name=names[asset]['name'], label=KINDS.get(kind,'Provento'),
                            cash_account=account, account_name=cash_accounts[account], cents=cents,
                            payment=payment.isoformat(), dates=dates.split(','), status='Data-com em aberto',
                            source=local_source or 'https://brapi.dev/docs',
                            source_name='Dados B3' if local_source else 'brapi')
                if kind=='unclassified':
                    item['status'] = 'Aguardando confirmação do tipo'
                elif closed:
                    item['status'] = book(db, accounts, booked, item, kind, dates)
                    booked = booked or item['status']=='Previsto no Extrato'
                result.append(item)
    return sorted(result, key=lambda item:(item['payment'], item['name'], item['cash_account']))


def book(db, accounts, installed, item, kind, dates):
    asset, account, payment, cents = (item[key] for key in ('asset','cash_account','payment','cents'))
    identity = asset, account, kind, payment
    if installed:
        prior = db.execute('''SELECT e.deleted,e.state,e.cents FROM investment_income_forecasts f
            JOIN lifecycle_entries e ON e.id=f.current_entry
            WHERE f.asset=? AND f.cash_account=? AND f.payout_type=? AND f.payment=?''',identity).fetchone()
        if prior:
            item['cents'] = prior[2]
            return 'Previsão removida' if prior[0] else 'Previsto no Extrato' if prior[1]==1 else 'Recebido'
    if table_exists(db, 'investment_payouts') and db.execute('''SELECT 1 FROM investment_payouts
            WHERE asset=? AND cash_account=? AND payout_type=? AND settlement_day=?''',identity).fetchone():
        return 'Já registrado em Proventos'
    key = sha256(str(identity).encode()).hexdigest()[:24]
    receipt = 'CALENDARIO-'+key
    entry = accounts.entry_lifecycle.save(dict(account_id=account,kind='income', state=1,
        expected_day=payment, amount=f'{cents//100}.{cents%100:02d}', request_key='payout-future-'+key,
        description=(item['label']+' · '+item['name'])[:150]))['id']
    store_payout(db, entry, dict(asset=asset,cash_account=account,payout_type=kind,day=dates.split(',')[-1],
                 settlement_day=payment,cents=cents,receipt=receipt))
    if not installed:
        db.execute('''CREATE TABLE investment_income_forecasts(
            asset INTEGER NOT NULL REFERENCES investment_assets(id),
            cash_account INTEGER NOT NULL REFERENCES accounts(id),
            payout_type TEXT NOT NULL, payment TEXT NOT NULL, record_dates TEXT NOT NULL,
            original_entry INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            current_entry INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id),
            gross_cents INTEGER NOT NULL CHECK(gross_cents>0),
            PRIMARY KEY(asset,cash_account,payout_type,payment))''')
        AuditTrail.install(db,tables=('investment_income_forecasts',))
    db.execute('INSERT INTO investment_income_forecasts VALUES(?,?,?,?,?,?,?,?)',
               (*identity,dates,entry,entry,cents))
    item['created'] = True
    return 'Previsto no Extrato'


def matching_forecast(db, credit):
    """Return the exact, still-open forecast represented by an identified bank row."""
    from investment_private_cash import matching_forecast as private_match
    private = private_match(db,credit)
    market = matching_market_forecast(db,credit)
    return (private or market) if not (private and market) else None


def matching_market_forecast(db, credit):
    if not table_exists(db, 'investment_income_forecasts'):
        return None
    identified = bank_matches(instruments(db),[credit])
    if not identified:
        return None
    asset,kind,payment = next(iter(identified))
    return db.execute('''SELECT e.id FROM investment_income_forecasts f
        JOIN lifecycle_entries e ON e.id=f.original_entry AND e.id=f.current_entry
        JOIN investment_payouts p ON p.entry_id=e.id
        WHERE f.asset=? AND f.payout_type=? AND f.payment=? AND f.cash_account=? AND f.gross_cents=?
          AND e.state=1 AND e.deleted=0 AND e.kind='income' AND e.account_id=f.cash_account
          AND e.expected_day=f.payment AND e.cents=f.gross_cents
          AND p.asset=f.asset AND p.cash_account=f.cash_account AND p.payout_type=f.payout_type
          AND p.settlement_day=f.payment AND p.cents=f.gross_cents''',
        (asset,kind,payment,credit['account'],credit['cents'])).fetchone()


def reconcile(db, accounts, today):
    from investment_private_cash import reconcile as reconcile_private
    reconcile_private(db,accounts,today)
    if not table_exists(db, 'investment_income_forecasts'):
        return
    availability = available_conditions(db,'credit.id')
    if table_exists(db,'investment_private_cash'):
        availability += ' AND NOT EXISTS (SELECT 1 FROM investment_private_cash p WHERE p.entry_id=credit.id)'
    unclaimed = payout_condition(db,'m.id')
    groups = defaultdict(list)
    for asset,account,kind,payment,entry,cents,revision,move,cash in db.execute(f'''
        SELECT f.asset,f.cash_account,f.payout_type,f.payment,e.id,e.cents,e.revision,m.id,m.cents
        FROM investment_income_forecasts f
        JOIN lifecycle_entries e ON e.id=f.original_entry AND e.id=f.current_entry
        JOIN investment_payouts p ON p.entry_id=e.id
        JOIN movements m ON m.account_id=f.cash_account AND m.day=f.payment
        LEFT JOIN lifecycle_entries credit ON credit.movement_id=m.id
        WHERE f.payment<=? AND e.state=1 AND e.deleted=0 AND e.kind='income'
          AND e.account_id=f.cash_account AND e.expected_day=f.payment AND e.cents=f.gross_cents
          AND p.asset=f.asset AND p.cash_account=f.cash_account AND p.payout_type=f.payout_type
          AND p.settlement_day=f.payment AND p.cents=f.gross_cents
          AND m.cents>0 AND m.deleted=0 AND m.transfer_id IS NULL
          AND (credit.id IS NULL OR (credit.deleted=0 AND credit.kind='income'))
          {availability}{unclaimed}''',(today.isoformat(),)):
        groups[account,payment].append((asset,kind,entry,cents,revision,move,cash))
    if not groups:
        return
    assets = instruments(db)
    for (account,payment), candidates in groups.items():
        credits = {}
        for *_,move,cents in candidates:
            credits[move] = dict(movement=move,account=account,day=payment,cents=cents)
        for move,description in db.execute('''SELECT id,description FROM movements
                WHERE account_id=? AND day=? AND cents>0 AND deleted=0 AND transfer_id IS NULL''',(account,payment)):
            if move in credits:
                credits[move]['memo'] = description
        identified = bank_matches(assets,credits.values())
        used = set()
        for asset,kind,entry,gross,revision,move,cents in candidates:
            matches = identified.get((asset,kind,payment),[])
            if len(matches)!=1 or move!=matches[0]['credit']['movement'] or move in used:
                continue
            if cents!=gross and not (kind=='jcp' and cents<gross):
                continue
            current = accounts.entry_lifecycle.adopt(movement_id=move)['id']
            accounts.entry_lifecycle.change_deleted(dict(entry_id=entry,expected_revision=revision,deleted=True))
            db.execute('UPDATE investment_payouts SET entry_id=?,cents=? WHERE entry_id=?',(current,cents,entry))
            db.execute('UPDATE investment_income_forecasts SET current_entry=? WHERE original_entry=?',(current,entry))
            used.add(move)
