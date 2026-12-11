"""Gross CDB valuation through the last published daily index before the cutoff."""

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from http.client import HTTPException
import json
from time import time

from investment_private_estimate import DAILY, compute, series, settled_application_rows
from investment_settlement import table_exists

REQUIRED = ('investment_fixed_titles','investment_fund_applications',
            'investment_fund_debits','lifecycle_entries')
SOURCE = 'Contrato · estimativa bruta'

class CdbValuation:
    def __init__(self, db, window_end=None):
        self.db = db
        self.window_end = window_end
        self.ready = all(table_exists(db, table) for table in REQUIRED)
        self.with_payments = self.ready and table_exists(db, 'investment_private_cash')

    def position(self, account, asset, day, quantity, cost):
        if not self.ready or cost is None or quantity<=0:
            return None
        record = self.db.execute('SELECT terms FROM investment_fixed_titles WHERE asset=?',(asset,)).fetchone()
        if not record:
            return None
        terms = json.loads(record[0])
        cutoff = date.fromisoformat(day)
        if terms.get('rate_type') not in DAILY or cutoff>date.fromisoformat(terms['expiry']):
            return None
        rows = settled_application_rows(self.db,account,asset,cutoff,cutoff+timedelta(days=1),verify_debit=True)
        if (not rows or sum(Decimal(qty) for _,_,qty in rows)!=quantity
                or sum(principal for _,principal,_ in rows)!=cost):
            return None
        if self.with_payments and self.db.execute("""
            SELECT 1 FROM investment_private_cash p JOIN lifecycle_entries e ON e.id=p.entry_id
            WHERE p.asset=? AND p.cash_account=? AND p.payment<=?
              AND e.deleted=0 AND e.state IN (2,3) LIMIT 1
        """,(asset,account,day)).fetchone():
            return None
        lots = [(date.fromisoformat(start),principal) for start,principal,_ in rows]
        first = min(start for start,_ in lots)
        if (cutoff-first).days>1826:
            return None
        if first==cutoff:
            return int(cost),None
        try:
            end=self.window_end or cutoff
            published=series(DAILY[terms['rate_type']],first,end-timedelta(days=1),int(time())//3600)
            daily={day:value for day,value in published.items() if day<cutoff}
            if (not daily or min(daily)>first+timedelta(days=7)
                    or max(daily)<cutoff-timedelta(days=7)):
                return None
            index_day = max(daily)
            accrual_end = index_day+timedelta(days=1)
            accrued = [(start,principal) for start,principal in lots if start<accrual_end]
            unaccrued = sum(principal for start,principal in lots if start>=accrual_end)
            result = compute(dict(terms,kind='CDB'),('principal',252,None,accrual_end,accrued),'gross',0,daily,{})
            return result['cents']+unaccrued,index_day.isoformat()
        except (OSError,HTTPException,ValueError,InvalidOperation,TypeError,KeyError,OverflowError):
            return None
