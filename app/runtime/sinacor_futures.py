"""Read the XP detailed day-trade futures note and reconcile the printed cash."""
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import re

from futures_trade_edits import futures_edit_terms

from sinacor_cash_trades import PRICE, QUANTITY, cents_from_text, fold

FILL = re.compile(
    rf'([CV])\s+([A-Z0-9]{{3,6}})\s*([FGHJKMNQUVXZ]\d{{2}})\s+'
    rf'@?(\d{{2}}/\d{{2}}/\d{{4}})\s+({QUANTITY})\s+({PRICE})\s+'
    rf'DAY\s+TRADE\s+({PRICE})\s+([DC])\s+({PRICE})', re.I,
)
CELL = re.compile(rf'(?<![\d.,])({PRICE})(?:\s*\|\s*([DC])\b)?', re.I)

def is_xp_futures(pages):
    for page in pages:
        lines = [fold(line) for line in page.splitlines()]
        if any('bm&f - deposito' in line for line in lines):
            return True
        if (any('mercadoria' in line and 'vencimento' in line and 'tipo negocio' in line for line in lines)
                and any('taxa registro bm&f' in line and 'irrf day trade' in line for line in lines)):
            return True
    return False


def day_value(value):
    return datetime.strptime(value, '%d/%m/%Y').date()

def cells(line, count):
    amounts = []
    for raw, direction in CELL.findall(line):
        cents = cents_from_text(raw)
        amounts.append((cents, direction.upper()))
    if len(amounts) != count:
        raise ValueError('Não foi possível separar os valores impressos no resumo BM&F.')
    return amounts

def signed(field):
    cents, direction = field
    if cents and not direction:
        raise ValueError('O débito ou crédito do resumo BM&F não está legível.')
    return -cents if direction == 'D' else cents

def parse_futures_note(pages, trading_day):
    """Accept only flat intraday positions with every component reconciled."""
    trades = []
    quantities = Counter()
    summaries = []
    trading_date = date.fromisoformat(trading_day)
    for page_index, page in enumerate(pages, 1):
        lines = [line.strip() for line in page.splitlines() if line.strip()]
        in_trades = False
        for index, line in enumerate(lines):
            normalized = fold(line)
            if 'mercadoria' in normalized and 'vencimento' in normalized and 'tipo negocio' in normalized:
                in_trades = True
                continue
            if normalized.startswith('venda disponivel'):
                in_trades = False
                summaries.append(lines[index:index+9])
            if not in_trades or not re.match(r'^[CV]\s+', line):
                continue
            row = FILL.fullmatch(line)
            if row is None:
                raise ValueError(f'Página {page_index}. Operação BM&F fora do formato de day trade suportado ou ilegível.')
            side, root, expiry_code, expiry, size, price, value, dc, fee = row.groups()
            expiry = day_value(expiry)
            size = int(size.replace('.', ''))
            price = Decimal(price.replace('.', '').replace(',', '.'))
            if not 0 < size <= 2**53-1 or price <= 0 or expiry < trading_date:
                raise ValueError(f'Página {page_index}. Quantidade, cotação ou vencimento do contrato inválido.')
            contract = (root+expiry_code).upper()
            side, dc = side.upper(), dc.upper()
            quantities[contract, expiry] += size if side == 'C' else -size
            adjustment = cents_from_text(value) * (-1 if dc == 'D' else 1)
            trades.append(dict(page=page_index, line=index+1, market='futuros', security=contract, side=side,
                futures_expiry=expiry.isoformat(), futures_adjustment_cents=adjustment,
                quantity=size, unit_price=str(price), gross_cents=abs(adjustment),
                fee_cents=cents_from_text(fee), option_month=None))
            if terms := futures_edit_terms(trades[-1]):
                trades[-1]['futures_cents_per_point'] = terms[0]
    if not trades or any(quantities.values()):
        raise ValueError('As quantidades de compra e venda BM&F não fecham por contrato e vencimento.')
    if len(summaries) != 1 or len(summaries[0]) < 8:
        raise ValueError('Confira o resumo e a projeção de IRRF da nota BM&F.')
    summary = summaries[0]
    consolidated = ('valor dos negocios' in fold(summary[0])
                    and 'irrf day trade (proj.)' in fold(summary[2])
                    and 'taxa registro bm&f' in fold(summary[2])
                    and 'total de custos operacionais' in fold(summary[4])
                    and 'total conta investimento' in fold(summary[6])
                    and 'total liquido da nota' in fold(summary[6]))
    operations = cells(summary[1], 5)
    if consolidated:
        normal_tax, projection, operational, registration, exchange = cells(summary[3], 5)
        projected = projection[0]
        other, iss, position, intraday, fees = cells(summary[5], 5)
        misc, broker_tax, investment, normal, subtotal, reported = cells(summary[7], 6)
        account_net = signed(investment) + signed(normal)
    else:
        headers = [fold(summary[i]) for i in (0,2,5,7)] if len(summary)==9 else []
        terms = [('venda disponivel','valor negocios'), ('irrf day trade','taxa registro bmf'),
                 ('ajuste da posicao','total das taxas'), ('irrf corretagem','total liquido da nota')]
        if (len(headers)!=len(terms) or any(one not in header or two not in header for header,(one,two) in zip(headers,terms))
                or '(projecao)' not in fold(summary[3])):
            raise ValueError('O resumo da XP não corresponde ao formato BM&F com IRRF projetado.')
        if not re.fullmatch(PRICE, summary[4]):
            raise ValueError('A projeção de IRRF da nota BM&F está ilegível.')
        projected = cents_from_text(summary[4])
        normal_tax, operational, registration, exchange = cells(summary[3], 4)
        other, iss, position, intraday, fees = cells(summary[6], 5)
        broker_tax, account, subtotal, reported = cells(summary[8], 4)
        misc = (0,'')
        account_net = signed(account)
    adjustment = sum(trade['futures_adjustment_cents'] for trade in trades)
    printed_fees = {
        'taxa operacional': operational[0], 'taxa registro bmf': registration[0],
        'taxa bmf': exchange[0], 'outros custos bmf': other[0], 'iss': iss[0],
    }
    fees_cents = sum(printed_fees.values())
    printed_projected = projected
    inferred = False
    # O PDF pode registrar projeção zero e, ainda assim, trazer líquido menor.
    # Apresentamos a diferença como hipótese, nunca como valor impresso.
    implied = adjustment - fees_cents - signed(reported)
    if (consolidated and projected == 0 and implied > 0
            and signed(subtotal) == adjustment - fees_cents
            and account_net == signed(reported)):
        projected = implied
        inferred = True
    net = adjustment - fees_cents - projected
    allowed_subtotals = {adjustment-fees_cents,net} if consolidated else {adjustment-fees_cents}
    fees_match = signed(fees) == -fees_cents
    account_matches = account_net == net
    if consolidated and iss[0]:
        before_tax = adjustment - (fees_cents - iss[0])
        if signed(fees) == -(fees_cents - iss[0]) and account_net == before_tax:
            fees_match = True
            account_matches = True
            allowed_subtotals.add(before_tax)
    # O campo "Total líquido (#)" da XP pode vir 0,00 ou com outro agregado; a conferência
    # segue exigindo negócios, custos, Conta Normal/Investimento e o Total líquido da nota.
    if (any(field[0] for field in [*operations[:4], normal_tax, position, broker_tax, misc])
            or sum(trade['fee_cents'] for trade in trades) != operational[0]
            or signed(operations[-1]) != adjustment or signed(intraday) != adjustment
            or not fees_match or (not consolidated and signed(subtotal) not in allowed_subtotals)
            or not account_matches or signed(reported) != net):
        raise ValueError('Os negócios, custos e projeção de IRRF não fecham com o líquido impresso da nota BM&F. Confira o PDF original da corretora, especialmente o IRRF day trade: um PDF convertido pode ter perdido esse valor.')
    if sum(abs(t['futures_adjustment_cents']) for t in trades) + fees_cents + projected > 2**53-1:
        raise ValueError('O valor da nota BM&F excede o limite desta conferência.')
    result = dict(trades=trades, market='futuros', gross_cents=adjustment,
                printed_fees=printed_fees, fees_cents=fees_cents,
                printed_subtotals={'ajuste day trade':adjustment, 'liquido antes da projecao':adjustment-fees_cents},
                reported_net_cents=net, calculated_net_cents=net, difference_cents=0,
                withholding_cents=0, bmf_projected_irrf_cents=projected)
    if inferred:
        result.update(bmf_irrf_inferred=True, bmf_printed_irrf_cents=printed_projected)
    return result
