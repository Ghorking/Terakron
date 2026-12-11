"""Estimate contract cash flows from the currently held, recorded applications."""

from investment_issue_estimate import ISSUES, positive, cents
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from functools import lru_cache
from http.client import HTTPException
import json
from threading import BoundedSemaphore
from time import time
from urllib.request import urlopen

from b3_settlement_days import CLOSED
from finance_validation import FinanceValidationError
from fund_registration import application_day
from investment_disposals import number
from investment_income_forecasts import positions
from investment_settlement import table_exists

PRODUCTS = frozenset({'CDB','RDB','LCI','LCA','LC','LF','LIG','LGI','CRI','CRA','Debênture','Tesouro Direto'})
DAILY = {'cdi':12,'cdi-plus':12,'selic':11}
MONTHLY = {'ipca':433,'igpm':189,'tr':226}
_slots = BoundedSemaphore(4)


def settled_application_rows(db,account,asset,cutoff,before,*,verify_debit=False):
    verified = ('''AND l.account_id=f.account AND l.kind='expense'
                   AND l.cents=f.invested_cents AND l.realized_day=COALESCE(f.settlement_day,f.day)'''
                if verify_debit else '')
    return db.execute(f'''SELECT COALESCE(f.settlement_day,f.day),f.invested_cents,p.quantity
        FROM investment_fund_applications f
        JOIN investment_positions p USING(account,asset,day)
        JOIN investment_fund_debits b USING(account,asset,day)
        JOIN lifecycle_entries l ON l.id=b.entry_id
        WHERE f.account=? AND f.asset=? AND l.deleted=0 AND l.state IN (2,3)
          AND COALESCE(f.settlement_day,f.day)<=? AND COALESCE(f.settlement_day,f.day)<?
          {verified}
        ORDER BY f.day''',(account,asset,cutoff.isoformat(),before.isoformat())).fetchall()

def inputs(db, title, data, today, *, require_residual=True):
    asset = number(data['asset'],'o título','asset')
    account = number(data['cash_account'],'a conta da posição','cash_account')
    payment = application_day(data['settlement_day'],'settlement_day')
    kind,base = data['kind'],data['basis']
    expiry = date.fromisoformat(title['expiry'])
    if title['kind'] in ISSUES:
        if kind not in {'principal','interest','amortization','combined'} or payment>expiry or (kind=='principal' and payment!=expiry):
            raise FinanceValidationError('Confira o evento e o vencimento da emissão.')
    elif kind not in {'principal','interest'} or not (
            (kind=='principal' and payment==expiry) or (kind=='interest' and payment<expiry)):
        raise FinanceValidationError('Confira o vencimento ou a data dos juros no contrato.')
    if base not in {'252','360','365'}:
        raise FinanceValidationError('Escolha a base de juros do contrato.')
    accrual = application_day(data['accrual_start'],'accrual_start') if data['accrual_start'] else None
    if accrual and accrual>=payment:
        raise FinanceValidationError('O início dos juros deve ser anterior ao pagamento.')
    if kind in {'interest','combined'} and not accrual:
        raise FinanceValidationError('Informe a data em que começa o período dos juros.')
    if not table_exists(db,'investment_fund_applications') or not table_exists(db,'investment_fund_debits'):
        raise FinanceValidationError('O valor aplicado deste título ainda não consta na Carteira.')
    rows = settled_application_rows(db,account,asset,today,min(payment,today+timedelta(days=1)))
    with localcontext() as context:
        context.prec = 48
        total_quantity = sum((Decimal(row[2]) for row in rows),Decimal(0))
        holding = positions(db,asset,today.isoformat()).get(account,0)
    if not rows or holding!=total_quantity:
        raise FinanceValidationError('A posição tem resgates, ajustes ou aplicações sem valor confirmado. Informe o valor do contrato.')
    if kind=='principal' and not accrual and table_exists(db,'investment_private_cash'):
        known = db.execute('''SELECT max(f.payment) FROM investment_private_cash f
            JOIN lifecycle_entries e ON e.id=f.entry_id
            WHERE f.asset=? AND f.cash_account=? AND f.kind IN ('interest','combined') AND e.deleted=0 AND f.payment<?''',
            (asset,account,payment.isoformat())).fetchone()[0]
        if known:
            accrual = date.fromisoformat(known)
    lots = [(date.fromisoformat(day),principal) for day,principal,_ in rows]
    if title['kind'] in ISSUES:
        if data.get('nominal'):
            balance = positive(data['nominal'],'Saldo nominal da posição')*100
            total = sum(value for _,value in lots)
            lots = [(start,balance*value/total) for start,value in lots]
        elif require_residual and table_exists(db,'investment_private_cash') and db.execute(
                "SELECT 1 FROM investment_private_cash f JOIN lifecycle_entries e ON e.id=f.entry_id WHERE f.asset=? AND f.cash_account=? AND f.kind IN ('amortization','combined') AND f.payment<? AND e.deleted=0",
                (asset,account,payment.isoformat())).fetchone():
            raise FinanceValidationError('Informe o saldo nominal da posição após as amortizações anteriores.')
    return kind,int(base),accrual,payment,lots


@lru_cache(maxsize=96)
def series(code, first, last, window):
    if not _slots.acquire(blocking=False):
        raise ValueError('Consulta de índices ocupada.')
    try:
        url = (f'https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados?formato=json'
               f'&dataInicial={first:%d/%m/%Y}&dataFinal={last:%d/%m/%Y}')
        with urlopen(url,timeout=6) as response:
            data = response.read(300_001)
        if len(data)>300_000:
            raise ValueError('Série excede o limite de consulta.')
        rows = json.loads(data)
        values = {}
        for item in rows:
            day = datetime.strptime(item['data'],'%d/%m/%Y').date()
            value = Decimal(item['valor'])
            if first<=day<=last and value.is_finite() and -20<value<50:
                values[day] = value
        return values
    finally:
        _slots.release()


def business_days(first,last,known,last_observed):
    for offset in range((last-first).days):
        day = first+timedelta(days=offset)
        if known is not None and day<=last_observed:
            if day in known:
                yield day
        elif day.year not in CLOSED:
            raise ValueError('Calendário de dias úteis indisponível para esse ano.')
        elif day.weekday()<5 and day.isoformat()[5:] not in CLOSED[day.year]:
            yield day


def month_shift(day,count):
    month = day.year*12+day.month-1+count
    return date(month//12,month%12+1,1)


def monthly_factor(first,last,values,lag):
    factor = Decimal(1)
    latest = max(values)
    used_projection = False
    month = first.replace(day=1)
    while month<last:
        next_month = month_shift(month,1)
        reference = month_shift(month,-lag)
        if reference>latest:
            used_projection = True
            reference = latest
        if reference not in values:
            raise ValueError('Falta uma competência do índice no Banco Central.')
        elapsed = (min(last,next_month)-max(first,month)).days
        factor *= (1+values[reference]/100)**(Decimal(elapsed)/monthrange(month.year,month.month)[1])
        month = next_month
    return factor,used_projection


def estimate(title,terms,today,tax_mode,lag,amortization=''):
    kind,basis,accrual,payment,lots = terms
    rate_type,rate = title['rate_type'],Decimal(title['rate'])
    if tax_mode not in ('person','gross') or lag not in ('0','1','2','3'):
        raise FinanceValidationError('Confira a tributação e a defasagem do índice.')
    if rate_type in DAILY and basis!=252:
        raise FinanceValidationError('Para CDI e Selic, use a convenção diária de 252 dias úteis.')
    first = min(max(day,accrual) if accrual else day for day,_ in lots)
    if (payment-first).days>1826:
        raise FinanceValidationError('Informe o valor do contrato para aplicações com mais de cinco anos de juros.')
    share = Decimal(0)
    if kind in {'amortization','combined'}:
        share = positive(amortization,'Percentual de amortização')/100
        if share>1:
            raise FinanceValidationError('A amortização deve ser de até 100% do saldo nominal.')
        if kind=='amortization':
            total = cents(sum(value for _,value in lots))
            net = cents(total*share)
            if not 0<net<=99_999_999_999:
                raise FinanceValidationError('Confira o valor da amortização.')
            return dict(cents=net,principal=total,gross_interest=0,ir=0,iof=0,projected=False,monthly=False)
    code = DAILY.get(rate_type) or MONTHLY.get(rate_type)
    window = int(time())//3600
    try:
        daily = {}
        monthly = {}
        if rate_type in MONTHLY:
            raw = series(code,month_shift(first,-4),min(today,payment),window)
            monthly = {day.replace(day=1):value for day,value in sorted(raw.items()) if day.day==1 or rate_type!='tr'}
            if not monthly or max(monthly)<month_shift(min(today,payment),-3):
                raise ValueError('Não há índice mensal recente publicado.')
        historical = basis==252 and any(year not in CLOSED for year in range(first.year,payment.year+1))
        if rate_type in DAILY or historical:
            daily = series(DAILY.get(rate_type,12),first-timedelta(days=30),min(today,payment),window)
            if not daily or min(daily)>first or max(daily)<min(today,payment)-timedelta(days=10):
                raise ValueError('A série diária está incompleta para o período.')
        result = compute(title,terms,tax_mode,int(lag),daily,monthly,share)
        return result
    except (OSError, HTTPException, ValueError, TypeError, KeyError, InvalidOperation, OverflowError) as error:
        raise FinanceValidationError(
            'Não foi possível calcular com o calendário e os índices disponíveis. Informe o valor do contrato.') from error


def compute(title,terms,tax_mode,lag,daily,monthly,share=Decimal(0)):
    kind,basis,accrual,payment,lots = terms
    rate_type,rate = title['rate_type'],Decimal(title['rate'])
    percent = rate/100
    exempt = title['kind'] in {'LCI','LCA','CRI','CRA'}
    latest = max(daily,default=date.min)
    principal_sum = gross = ir = iof = 0
    projected = False
    with localcontext() as ctx:
        ctx.prec = 42
        for start,principal in lots:
            first = max(start,accrual) if accrual else start
            days = list(business_days(first,payment,daily or None,latest)) if basis==252 else []
            ticks = len(days) if basis==252 else (payment-first).days
            factor = Decimal(1)
            if rate_type in DAILY:
                multiplier = percent if rate_type in {'cdi','selic'} else 1
                for day in days:
                    projected |= day>latest
                    factor *= 1+daily[day if day<=latest else latest]/100*multiplier
            if rate_type in MONTHLY:
                factor,assumed = monthly_factor(first,payment,monthly,lag)
                projected |= assumed
            if rate_type not in {'cdi','selic'}:
                factor *= (1+percent)**(Decimal(ticks)/basis)
            earned = int((principal*(factor-1)).to_integral_value(rounding=ROUND_HALF_UP))
            principal_sum += principal
            gross += earned
            days_held = (payment-start).days
            if tax_mode=='person' and not exempt and earned>0:
                iof_rate = max(0,(30-days_held)*100//30) if kind=='principal' else 0
                lot_iof = int((Decimal(earned)*iof_rate/100).to_integral_value(rounding=ROUND_HALF_UP))
                ir_rate = Decimal('22.5') if days_held<=180 else 20 if days_held<=360 else Decimal('17.5') if days_held<=720 else 15
                ir += int((Decimal(earned-lot_iof)*ir_rate/100).to_integral_value(rounding=ROUND_HALF_UP))
                iof += lot_iof
    principal_sum = cents(Decimal(principal_sum))
    net = (principal_sum if kind=='principal' else cents(principal_sum*share))+gross-ir-iof
    if not 0<net<=99_999_999_999:
        raise ValueError('Valor estimado fora do intervalo.')
    return dict(cents=net,principal=principal_sum,gross_interest=gross,ir=ir,iof=iof,
        projected=projected,monthly=rate_type in MONTHLY,exempt=exempt,accrual=accrual.isoformat() if accrual else None)
