"""Calculate indicative Treasury coupon dates from the official semiannual rules."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP, localcontext
import json
import re

from b3_settlement_days import CLOSED
from investment_settlement import table_exists
from note_market import folded

SOURCE = 'https://www.tesourodireto.com.br/produtos/dados-sobre-titulos/pagamento-de-juros'


def titles(db):
    if not table_exists(db,'investment_fixed_titles'):
        return {}
    return {identity:{**json.loads(terms),'name':name} for identity,name,terms in db.execute('''
        SELECT a.id,a.name,t.terms FROM investment_fixed_titles t
        JOIN investment_assets a ON a.id=t.asset WHERE a.kind='Tesouro Direto' ''')}


def family(title):
    name = folded(title)
    if re.fullmatch(r'(?:TESOURO )?PREFIXADO COM JUROS SEMESTRAIS(?: \d{4})?|NTN F', name):
        return 'fixed'
    if re.fullmatch(r'(?:TESOURO )?(?:IPCA|IGP M) COM JUROS SEMESTRAIS(?: \d{4})?|NTN [BC]', name):
        return 'indexed'
    return None


def payment_day(day):
    while day.year in CLOSED:
        if day.weekday()<5 and day.isoformat()[5:] not in CLOSED[day.year]:
            return day
        day += timedelta(days=1)
    return None


def coupons(title, today):
    family_name = family(title['title'])
    if not family_name:
        return
    maturity = date.fromisoformat(title['expiry'])
    if ((family_name=='fixed' and (maturity.month,maturity.day)!=(1,1))
            or (family_name=='indexed' and (maturity.month,maturity.day) not in
                {(2,15),(5,15),(8,15),(11,15),(1,1),(7,1),(4,1),(10,1)})):
        return
    end = today+timedelta(days=90)
    months = {maturity.month,(maturity.month+5)%12+1}
    for year in range(today.year,end.year+1):
        for month in sorted(months):
            nominal = date(year,month,maturity.day)
            actual = payment_day(nominal)
            if nominal<=maturity and actual and today<actual<=end:
                with localcontext() as calc:
                    calc.prec = 40
                    unit = (Decimal('1.10').sqrt()-1)*1000 if family_name=='fixed' else None
                yield actual, unit


def estimate(db, today):
    from investment_income_forecasts import positions
    names = dict(db.execute('SELECT id,name FROM accounts WHERE active=1'))
    results = []
    for asset,title in titles(db).items():
        scheduled = list(coupons(title,today))
        if not scheduled:
            continue
        holdings = positions(db,asset,today.isoformat())
        for account,quantity in holdings.items():
            if quantity<=0 or account not in names:
                continue
            for actual,unit in scheduled:
                cents = None if unit is None else int((unit*quantity*100).to_integral_value(rounding=ROUND_HALF_UP))
                results.append(dict(asset=asset,name=title['name'],label='Cupom do Tesouro',
                    cash_account=account,account_name=names[account],cents=cents,
                    payment=actual.isoformat(),dates=[], source=SOURCE, source_name='Tesouro Direto',
                    status='Estimativa pela posição atual' if cents is not None else 'Aguardando valor oficial do cupom'))
    return results
