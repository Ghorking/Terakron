"""Cash estimates for securities whose payment follows an issue schedule."""
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from finance_validation import FinanceValidationError
from fund_registration import application_day
from investment_income_treasury import family, payment_day
from investment_records import decimal
from note_market import folded

ISSUES = {'CRI', 'CRA', 'Debênture'}



def positive(value, label):
    result = Decimal(decimal(value, label, field='price'))
    if result <= 0:
        raise FinanceValidationError(f'Confira {label.lower()}.')
    return result


def cents(value):
    return int(Decimal(value).to_integral_value(rounding=ROUND_HALF_UP))


def treasury(db, title, data, today):
    from investment_private_estimate import inputs
    from investment_income_treasury import coupons
    payment = application_day(data['settlement_day'], 'settlement_day')
    maturity = date.fromisoformat(title['expiry'])
    due = payment_day(maturity) or maturity
    coupon = family(title['title'])
    name = folded(title['title'])
    kind = data['kind']
    if kind == 'interest':
        if payment>=due or not coupon or not any(day==payment for day,_ in coupons(title,payment-timedelta(days=1))):
            raise FinanceValidationError('Selecione uma data de cupom anterior ao vencimento. O resgate inclui o cupom final.')
    elif kind != 'principal' or payment != due:
        raise FinanceValidationError('Confira a data de vencimento do título.')
    if data['tax_mode'] not in ('person','gross'):
        raise FinanceValidationError('Confira a opção de tributação.')
    fixed = coupon == 'fixed' or name.startswith('TESOURO PREFIXADO') or name == 'LTN'
    if not fixed and not coupon and not any(name.startswith(prefix) for prefix in ('TESOURO SELIC','TESOURO IPCA','LFT','NTN B PRINCIPAL')):
        raise FinanceValidationError('Para este fluxo do Tesouro, informe o líquido do demonstrativo.')
    unit = Decimal(1000) if fixed else positive(data.get('nominal',''), 'Valor nominal atualizado por título')
    if coupon == 'indexed' and ('IGP' in name or name == 'NTN C'):
        raise FinanceValidationError('Confira o cupom desta série no demonstrativo.')
    # Reuse the funded-lot reconciliation, including partial-disposal safeguards.
    inputs(db, dict(title,expiry=payment.isoformat()),dict(data,kind='principal',accrual_start=''),today)
    rows = db.execute("""SELECT COALESCE(f.settlement_day,f.day),f.invested_cents,p.quantity
        FROM investment_fund_applications f JOIN investment_positions p USING(account,asset,day)
        JOIN investment_fund_debits b USING(account,asset,day) JOIN lifecycle_entries e ON e.id=b.entry_id
        WHERE f.account=? AND f.asset=? AND e.deleted=0 AND e.state IN (2,3)
        AND COALESCE(f.settlement_day,f.day)<=? AND COALESCE(f.settlement_day,f.day)<?""",
        (data['cash_account'],data['asset'],today.isoformat(),payment.isoformat()))
    coupon_rate = (Decimal('1.10') if fixed else Decimal('1.06')).sqrt()-1
    gross = cost = income_tax = iof = 0
    for start, invested, qty in rows:
        total = Decimal(qty)*unit*100
        receipt = cents((total if kind=='principal' else 0)+(total*coupon_rate if coupon else 0))
        taxable = max(0,receipt-(invested if kind=='principal' else 0))
        days = (payment-date.fromisoformat(start)).days
        if data['tax_mode']=='person':
            levy = cents(Decimal(taxable)*max(0,(30-days)*100//30)/100) if kind=='principal' else 0
            rate = Decimal('22.5') if days<=180 else 20 if days<=360 else Decimal('17.5') if days<=720 else 15
            iof += levy
            income_tax += cents(Decimal(taxable-levy)*rate/100)
        gross += receipt
        cost += invested
    net = gross-income_tax-iof
    if not 0 < net <= 99_999_999_999:
        raise FinanceValidationError('Confira a quantidade e o valor por título.')
    return dict(cents=net,principal=cost,gross_interest=gross-(cost if kind=='principal' else 0),
                ir=income_tax,iof=iof,projected=False,monthly=False)

