"""Cumulative monthly asset return and published reference series."""

from calendar import monthrange
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
import json
from time import time

from investment_notes import classified_trades
from investment_note_actions import active_note
from investment_payouts import list_rows
from investment_private_estimate import series
from investment_review import SERIES, exists
from investment_valuation import match_security, registered_securities, valuation_points


def month_end(year, month, shift=0):
    year, month = divmod(year * 12 + month - 1 + shift, 12)
    month += 1
    return date(year, month, monthrange(year, month)[1])


def asset_flows(db, asset, account, first, last):
    flows = {}
    gaps = set()

    def add(day, amount):
        when = date.fromisoformat(day)
        flows[when] = flows.get(when, 0) + amount

    args = (asset, first.isoformat(), last.isoformat(), account, account)
    reversed_entries = {row[0] for row in db.execute('SELECT entry_id FROM investment_operation_reversals')} if (
        exists(db, 'investment_operation_reversals')) else set()

    if exists(db, 'investment_fund_debits'):
        applications = db.execute("""
            SELECT d.day,p.invested_cents,p.settlement_day,e.id,e.state,e.deleted,e.realized_day,e.cents,e.kind,e.account_id,d.account
            FROM investment_fund_debits d JOIN investment_fund_applications p USING(account,asset,day)
            LEFT JOIN lifecycle_entries e ON e.id=d.entry_id
            WHERE d.asset=? AND d.day BETWEEN ? AND ? AND (? IS NULL OR d.account=?)
        """, args)
        for day, amount, settlement, entry, state, deleted, realized, cents, kind, cash, expected in applications:
            if entry in reversed_entries:
                continue
            if state in (2,3) and not deleted and realized and realized==settlement and realized<=last.isoformat() and cents==amount and kind=='expense' and cash==expected and day[:7]==realized[:7]:
                add(day, amount)
            else:
                gaps.add(date.fromisoformat(day))

    debit_join = ('LEFT JOIN investment_fund_debits d USING(account,asset,day)' if
                  exists(db, 'investment_fund_debits') else '')
    manual = 'AND d.entry_id IS NULL' if debit_join else ''
    gaps.update(date.fromisoformat(day) for day, in db.execute(f"""
        SELECT p.day FROM investment_positions p {debit_join}
        WHERE p.asset=? AND p.day BETWEEN ? AND ? AND (? IS NULL OR p.account=?) {manual}
    """, args))

    if exists(db,'investment_disposals'):
        disposals = db.execute("""
            SELECT d.day,d.cents,d.settlement_day,e.id,e.state,e.deleted,e.realized_day,e.cents,e.kind,e.account_id,d.cash_account
            FROM investment_disposals d LEFT JOIN lifecycle_entries e ON e.id=d.entry_id
            WHERE d.asset=? AND d.day BETWEEN ? AND ? AND (? IS NULL OR d.account=?)
        """, args)
        for day, amount, settlement, entry, state, deleted, realized, cents, kind, cash, expected in disposals:
            if entry in reversed_entries:
                continue
            if state in (2,3) and not deleted and realized and realized==settlement and realized<=last.isoformat() and cents==amount and kind=='income' and cash==expected and day[:7]==realized[:7]:
                add(day, -amount)
            else:
                gaps.add(date.fromisoformat(day))

    if exists(db,'investment_notes'):
        identifiers=registered_securities(db)
        active=active_note(db)
        for day, trades in db.execute(f"""
            SELECT trading_day,trades_json FROM investment_notes
            WHERE {active} AND trading_day BETWEEN ? AND ? AND (? IS NULL OR account_id=?)
        """,args[1:]):
            for trade in json.loads(trades):
                match=match_security(trade,identifiers)
                if not match or match[0]!=asset:
                    continue
                regular=classified_trades([trade])['regular'] if trade.get('day_trade_quantity') else [trade]
                for leg in regular:
                    gross=leg['gross_cents']
                    add(day,(gross if leg['side']=='C' else -gross)+leg.get('fee_cents',0))

    for row in list_rows(db, first.isoformat(), last.isoformat(), account, by_payment=True):
        if row['asset']==asset and row['status']=='recebido':
            add(row['settlement'], -row['cents'])

    if exists(db,'investment_payout_links'):
        for day, amount in db.execute("""
            SELECT m.day,m.cents FROM investment_payout_links l JOIN movements m ON m.id=l.movement
            WHERE l.asset=? AND m.day BETWEEN ? AND ? AND (? IS NULL OR m.account_id=?)
            AND m.deleted=0 AND m.transfer_id IS NULL AND m.cents>0
        """,args):
            add(day,-amount)

    if exists(db,'investment_events'):
        gaps.update(date.fromisoformat(day) for day, in db.execute("""
            SELECT day FROM investment_events
            WHERE asset=? AND day BETWEEN ? AND ? AND (? IS NULL OR account=? OR account IS NULL)
        """,args))

    if exists(db,'investment_corporate_events'):
        gaps.update(date.fromisoformat(day) for day, in db.execute("""
            SELECT day FROM investment_corporate_events
            WHERE (asset=? OR target_asset=?) AND day BETWEEN ? AND ?
              AND (? IS NULL OR account IS NULL OR account=? OR target_account=?)
        """,(args[0],args[0],args[1],args[2],args[3],args[3],args[3])))

    # Private cash can include amortization that needs a reviewed adjustment to principal.
    if exists(db,'investment_private_cash'):
        gaps.update(date.fromisoformat(day) for day, in db.execute("""
            SELECT p.payment FROM investment_private_cash p JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.asset=? AND p.payment BETWEEN ? AND ? AND (? IS NULL OR p.cash_account=?)
            AND e.deleted=0 AND e.state IN (2,3)
        """,args))
    return flows, gaps


def covered(point, cutoff):
    if point['missing'] or point['cents'] is None or any(Decimal(row['quantity'])<0 for row in point['holdings']):
        return False
    return all((cutoff-date.fromisoformat(quote['day'])).days<=7 for quote in point['quotes'].values())


def monthly_returns(db, asset, account, ends):
    if not exists(db,'investment_assets'):
        return ends, [None]*len(ends), False
    pts=valuation_points(db,[day.isoformat() for day in ends],account_id=account,asset_id=asset,
                         include_holdings=True,market_quotes=True,historical_market=True)
    flows,gaps=asset_flows(db,asset,account,ends[0]+timedelta(days=1),ends[-1])
    start=next((i for i,(point,day) in enumerate(zip(pts[:-1],ends)) if
                point['holdings'] and point['cents'] and point['cents']>0 and covered(point,day)),None)
    if start is None:
        return ends,[None]*len(ends),False
    pts,ends=pts[start:],ends[start:]
    values=[0.0]
    factor=Decimal(1)
    estimated=bool(pts[0].get('estimated_positions'))
    for opening,closing,left,right in zip(pts,pts[1:],ends,ends[1:]):
        if (factor is None or not opening['cents'] or not covered(closing,right)
                or any(left<day<=right for day in gaps)):
            factor=None
            values.append(None)
            continue
        events=[(day,value) for day,value in flows.items() if left<day<=right]
        capital=Decimal(opening['cents'])+sum(Decimal(value)*(right-day).days/(right-left).days for day,value in events)
        gain=closing['cents']-opening['cents']-sum(value for _,value in events)
        if capital<=0 or capital+gain<0:
            factor=None
            values.append(None)
            continue
        factor*=1+gain/capital
        values.append(round(float((factor-1)*100),6))
        estimated=estimated or bool(closing.get('estimated_positions'))
    return ends,values,estimated


def compounded_reference(name, code, ends, cache_hour):
    values=[0.0]
    factor=Decimal(1)
    first=ends[0]+timedelta(days=1)
    try:
        rates=series(code,first,ends[-1],cache_hour)
    except (OSError,HTTPException,ValueError,InvalidOperation,TypeError,KeyError):
        return dict(name=name,values=[None]*len(ends),status='Fonte indisponível')
    for end in ends[1:]:
        rate=rates.get(end.replace(day=1))
        if rate is None:
            values.extend([None]*(len(ends)-len(values)))
            break
        factor*=1+rate/100
        values.append(round(float((factor-1)*100),6))
    return dict(name=name,values=values,status='Publicação incompleta' if None in values else 'Publicado')


def comparison(db, asset, account, cutoff, today, months):
    if cutoff>today or cutoff.year<1901 or months not in (3,6,12):
        raise ValueError('Confira o período.')
    last=month_end(cutoff.year,cutoff.month)
    if last>=today:
        last=month_end(today.year,today.month,-1)
    ends=[month_end(last.year,last.month,shift) for shift in range(-months,1)]
    if not exists(db,'investment_assets') or not db.execute(
            'SELECT 1 FROM investment_assets WHERE id=?',(asset,)).fetchone():
        raise ValueError('Selecione um ativo cadastrado.')
    ends,values,estimated=monthly_returns(db,asset,account,ends)
    cache_hour=int(time()//3600)
    with ThreadPoolExecutor(max_workers=4) as workers:
        references=list(workers.map(lambda item:compounded_reference(*item,ends,cache_hour),SERIES))
    status=('Publicado' if all(value is not None for value in values) else
            'Cobertura parcial' if any(value is not None for value in values[1:]) else
            'Sem histórico suficiente')
    return dict(dates=[day.isoformat() for day in ends],
                series=[dict(name='Ativo',values=values,status=status),*references],estimated=estimated)


