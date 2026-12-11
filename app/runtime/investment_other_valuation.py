"""Estimate other assets from settled receipts, using only available index observations."""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, DecimalException, ROUND_HALF_UP, localcontext
from http.client import HTTPException
import json
from time import time

from b3_settlement_days import CLOSED
from investment_private_estimate import DAILY, MONTHLY, business_days, month_shift, series
from investment_settlement import table_exists
from account_dates import today_in_sao_paulo


def factor(terms, start, end, daily, monthly):
    if end <= start:
        return Decimal(1)
    index = terms['index']
    ratio = Decimal(terms['index_percent']) / 100
    annual = Decimal(terms['annual_rate']) / 100
    amount = Decimal(1)
    if index != 'IPCA' or annual:
        known_calendar = all(year in CLOSED for year in range(start.year, end.year + 1))
        if not known_calendar and not daily:
            raise ValueError('Calendário indisponível.')
        days = list(business_days(start,end,None if known_calendar else daily,max(daily, default=date.min)))
        if index in ('CDI','Selic'):
            for day in days:
                amount *= 1 + daily[day] * ratio / 100
        if annual:
            amount *= (1 + annual) ** (Decimal(len(days)) / 252)
    if index == 'IPCA':
        month = start.replace(day=1)
        while month < end:
            after = month_shift(month,1)
            days = (min(end,after)-max(start,month)).days
            amount *= (1 + monthly[month] * ratio / 100) ** (Decimal(days)/monthrange(month.year,month.month)[1])
            month = after
    return amount


def estimate_other(db, account, asset, day, quantity, cost, cutoff_end=None):
    if not all(table_exists(db,name) for name in ('investment_receipt_terms','investment_fund_debits','lifecycle_entries')):
        return None
    rows = db.execute('''SELECT f.settlement_day,f.invested_cents,p.quantity,t.terms
        FROM investment_fund_applications f JOIN investment_positions p USING(account,asset,day)
        JOIN investment_receipt_terms t USING(account,asset,day)
        JOIN investment_fund_debits b USING(account,asset,day) JOIN lifecycle_entries e ON e.id=b.entry_id
        WHERE f.account=? AND f.asset=? AND f.settlement_day<=? AND e.deleted=0 AND e.state IN (2,3)
        AND e.account_id=f.account AND e.kind='expense' AND e.cents=f.invested_cents
        AND e.realized_day=f.settlement_day ORDER BY f.day''',(account,asset,day)).fetchall()
    if not rows or cost is None or quantity<=0:
        return None
    purchased = sum(Decimal(row[2]) for row in rows)
    if purchased<=0 or quantity>purchased or (quantity!=purchased and len(rows)!=1):
        return None
    share = quantity / purchased
    if abs(sum(row[1] for row in rows)*share - cost) > Decimal('0.5'):
        return None
    end = date.fromisoformat(day)
    total = Decimal(0)
    observed = end
    try:
        with localcontext() as ctx:
            ctx.prec=42
            for settlement,cents,_,raw in rows:
                terms=json.loads(raw)
                if terms.get('correction') != 'auto':
                    return None
                start=date.fromisoformat(settlement)
                if (end-start).days>1826 or (terms.get('expiry') and day>terms['expiry']):
                    return None
                daily,monthly={},{}
                index=terms['index']
                through=end
                last=min(cutoff_end or end,today_in_sao_paulo())
                if start<end:
                    window=int(time())//3600
                    known=all(year in CLOSED for year in range(start.year,end.year+1))
                    if index in ('CDI','Selic') or not known:
                        code=DAILY['selic' if index=='Selic' else 'cdi']
                        daily=series(code,start-timedelta(days=7),last,window)
                        if not known and (not daily or max(daily)<end-timedelta(days=5)):
                            return None
                    if index=='IPCA':
                        monthly=series(MONTHLY['ipca'],start.replace(day=1),last,window)
                        # Never apply the current month's IPCA retrospectively before the month closes.
                        monthly={m:v for m,v in monthly.items() if month_shift(m,1)<=end and
                                 (end==today_in_sao_paulo() or month_shift(m,2)<=end)}
                        if not monthly:
                            return None
                        through=min(end,month_shift(max(monthly),1))
                        if through<=start:
                            return None
                        observed=min(observed,through)
                total += Decimal(cents-terms.get('fees_cents',0))*factor(terms,start,through,daily,monthly)
            return int((total*share).to_integral_value(rounding=ROUND_HALF_UP)),observed.isoformat()
    except (OSError,HTTPException,ValueError,KeyError,DecimalException,OverflowError):
        return None
