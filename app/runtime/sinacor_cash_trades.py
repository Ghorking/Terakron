"""Read cash-market and ordinary option trades from one SINACOR note."""

from dataclasses import dataclass
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP, localcontext
import re
import unicodedata

from option_symbols import OPTION_SYMBOL


PRICE = r'(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+),[0-9]{2,8}'
QUANTITY = r'(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+)'
TRADE = re.compile(
    rf'\d+-BOVESPA\s+(?P<side>[CV])\s+(?P<market>VISTA|FRACION[ÁA]RIO|OP[CÇ][AÃ]O DE (?:COMPRA|VENDA)(?:\.\.\.?)?)\s+'
    rf'(?P<security>.+?)\s+(?:(?P<flags>[D@#2]+)\s+)?'
    rf'(?P<quantity>{QUANTITY})\s+(?P<price>{PRICE})\s+'
    rf'(?P<total>{PRICE})\s+(?P<direction>[DC])', re.IGNORECASE,
)
FUTURES_TRADE = re.compile(
    r'^(?:(?:\d+\s*-\s*)?BM\s*&?\s*F\s+[CV]\s+|'
    r'\d+\s*-\s*(?:BOVESPA|B3)\s+[CV]\s+(?:MERCADO\s+)?FUTUROS?\b)',
    re.IGNORECASE,
)


@dataclass(frozen=True)
class CashTrade:
    page: int
    line: int
    market: str
    security: str
    side: str
    quantity: int
    unit_price: Decimal
    gross_cents: int
    flags: str
    option_code: str | None = None
    option_month: str | None = None


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.lower()) if not unicodedata.combining(c))


def day_trade_quantities(note, partial_groups=None):
    """Allocate only quantities evidenced by marked buys and sells within one note."""
    groups = defaultdict(lambda: {'C': [], 'V': []})
    result = [0] * len(note.trades)
    for index, trade in enumerate(note.trades):
        if 'D' not in trade.flags:
            continue
        market = 'avista' if trade.market in ('vista','fracionario') else trade.market
        key = (market, ' '.join(trade.security.upper().split()), trade.option_month)
        groups[key][trade.side].append(index)
    for (_, name, _), sides in groups.items():
        totals = {side: sum(note.trades[i].quantity for i in indices) for side, indices in sides.items()}
        paired = min(totals.values())
        if not paired:
            raise ValueError(f'{name}: falta a compra ou venda correspondente marcada como day trade nesta nota.')
        for side, indices in sides.items():
            if totals[side] == paired:
                for index in indices:
                    result[index] = note.trades[index].quantity
            elif len(indices) == 1:
                result[indices[0]] = paired
            else:
                if partial_groups is None:
                    raise ValueError(f'{name}: a nota não identifica como distribuir a quantidade parcial entre as operações marcadas.')
                remaining=paired
                for index in indices:
                    result[index]=min(note.trades[index].quantity,remaining)
                    remaining-=result[index]
                partial_groups.append(dict(security=name, side=side, lines=[index+1 for index in indices]))
    return result


@dataclass(frozen=True)
class CashNote:
    broker: str
    number: str
    trading_day: str
    trades: tuple[CashTrade, ...]
    rounded_average_lines: tuple[tuple[int, int], ...] = ()
    printed_volume_cents: int | None = None


@dataclass(frozen=True)
class CashSettlement:
    gross_cents: int
    fees_cents: int
    withholding_cents: int
    net_cents: int
    fees_by_trade: tuple[int, ...]


def reconcile_cash_note(note, *, fees_cents, withholding_cents, reported_net_cents):
    """Check reported cash and allocate costs using exact cent arithmetic."""
    if (type(fees_cents) is not int or type(withholding_cents) is not int
            or min(fees_cents, withholding_cents) < 0 or type(reported_net_cents) is not int):
        raise ValueError('Informe taxas, IRRF e líquido em centavos.')
    gross = sum(trade.gross_cents if trade.side == 'V' else -trade.gross_cents for trade in note.trades)
    net = gross - fees_cents - withholding_cents
    if net != reported_net_cents:
        raise ValueError('O líquido informado diverge do total das operações, taxas e IRRF.')
    base = sum(trade.gross_cents for trade in note.trades)
    if base <= 0:
        raise ValueError('Não há operações com valor para ratear.')
    shares = [divmod(trade.gross_cents * fees_cents, base) for trade in note.trades]
    fees = [share for share, _ in shares]
    remaining = fees_cents - sum(fees)
    order = sorted(range(len(shares)), key=lambda index: -shares[index][1])
    for index in order[:remaining]:
        fees[index] += 1
    return CashSettlement(gross, fees_cents, withholding_cents, net, tuple(fees))


def _xp_page_header(page, page_index):
    lines = page.splitlines()
    labels = [' '.join(fold(line).split()) for line in lines]
    header = next((i for i, label in enumerate(labels)
                   if 'data pregao' in label
                   and re.search(r'\b(?:numero da|n[ro]?\.?)\s+nota\b', label)), None)
    if header is None or header + 1 == len(lines):
        raise ValueError(f'Página {page_index}. Número e data do pregão ausentes.')
    if not any('xp investimentos corretora' in label for label in labels):
        raise ValueError(f'Página {page_index}. Corretora do leiaute XP não identificada.')
    values = lines[header + 1]
    day = re.search(r'\b\d{2}/\d{2}/\d{4}\b', values)
    # Header columns use whitespace padding. Exclude the printed page number.
    number = re.search(r'(?<![\w/])\d[\d.]{3,15}\b(?!/)', values)
    if day is None or number is None:
        raise ValueError(f'Página {page_index}. Número ou data da nota ilegível.')
    try:
        trading_day = datetime.strptime(day[0], '%d/%m/%Y').date().isoformat()
    except ValueError as error:
        raise ValueError(f'Página {page_index}. Data do pregão inválida.') from error
    key = (number[0].replace('.', ''), trading_day)
    order = None
    if 'folha' in labels[header] and number.end() < day.start():
        order = re.fullmatch(r'\s*(\d{1,3})(?:\s*(?:/|de)\s*(\d{1,3}))?\s*',
                             values[number.end():day.start()], re.I)
    return key, order


def _join_detailed_xp_pages(pages):
    """The XP detailed print repeats the owner block and numbers pages per note."""
    result = []
    physical_pages = []
    previous = None
    for index, page in enumerate(pages, 1):
        lines = [' '.join(fold(line).split()) for line in page.splitlines() if line.strip()]
        if not lines or lines[0] != 'nota de negociacao':
            result.append(page)
            physical_pages.append([index-1])
            previous = None
            continue
        reference = next((i for i,line in enumerate(lines[:6]) if line.startswith('data de referencia:')), None)
        geometry = re.fullmatch(r'folha detalhada xp: ([1-9]\d{0,2})',lines[-1])
        footer = geometry or next((re.search(r'\s(\d{1,3})$', line) for line in lines if line.startswith('xp investimentos corretora de cambio')), None)
        if (reference is not None and not footer and previous
                and previous[0] == tuple(lines[reference:reference+3])
                and 'bm&f - deposito' in fold(result[-1])
                and any('total liquido da nota' in line for line in lines)
                and not any('data pregao' in line for line in lines)):
            result[-1] += '\n' + page
            physical_pages[-1].append(index-1)
            previous = None
            continue
        if reference is None or not footer:
            result.append(page)
            physical_pages.append([index-1])
            previous = None
            continue
        identity = tuple(lines[reference:reference+3])
        sequence = int(footer[1])
        has_header = any('data pregao' in line and 'nota' in line for line in lines)
        if has_header and sequence == 1:
            result.append(page)
            physical_pages.append([index-1])
        elif not has_header and previous == (identity, sequence-1):
            result[-1] += '\n' + page
            physical_pages[-1].append(index-1)
        else:
            raise ValueError(f'Página {index}. Confira a sequência e a identificação das folhas da nota XP.')
        previous = identity, sequence
    return zip(result, physical_pages)


def group_xp_note_pages(pages, *, physical=False):
    """Identify contiguous notes and verify each printed page sequence."""
    groups = []
    seen = set()
    pages = _join_detailed_xp_pages(pages)
    for page_index, (page, source_pages) in enumerate(pages, start=1):
        key, order = _xp_page_header(page, page_index)
        if not groups or groups[-1][0] != key:
            if key in seen:
                raise ValueError('As folhas de uma mesma nota precisam estar juntas.')
            groups.append((key, [], [], []))
            seen.add(key)
        _, note_pages, numbering, physical_pages = groups[-1]
        note_pages.append(page)
        physical_pages.extend(source_pages)
        if order:
            numbering.append((len(note_pages),int(order[1]),int(order[2]) if order[2] else None))
    for _, note_pages, numbering, _ in groups:
        if any(index != printed or (total is not None and total != len(note_pages))
               for index, printed, total in numbering):
            raise ValueError('A sequência das folhas da nota está incompleta, repetida ou fora de ordem.')
    return [(key, indexes if physical else note_pages) for key, note_pages, _, indexes in groups]


def parse_xp_note(pages):
    """Identify a single XP note by its printed header before reading trades."""
    groups = group_xp_note_pages(pages)
    if len(groups) != 1:
        raise ValueError('O PDF precisa conter uma única nota de corretagem.')
    ((number, trading_day), pages), = groups
    volumes = set()
    for page in pages:
        labels = [' '.join(fold(line).split()) for line in page.splitlines()]
        for label in labels:
            volume = re.search(r'\bvalor das operacoes\s*:?\s*(?:r\$\s*)?([\d.]+,\d{2})(?![\d.,])', label)
            if volume:
                volumes.add(cents_from_text(volume[1]))
    rounded_lines = []
    trades = tuple(parse_cash_trades(pages, rounded_lines=rounded_lines, trading_day=trading_day))
    if volumes and volumes != {sum(trade.gross_cents for trade in trades)}:
        raise ValueError('O valor bruto das operações lidas diverge do resumo da nota. Confira todas as folhas.')
    # 07/12/2026: com preço médio arredondado, uma diferença de centavos entre as operações e o
    # líquido impresso não bloqueia mais a leitura. O líquido impresso prevalece e a diferença
    # aparece na conferência e fica registrada após a importação.
    return CashNote('XP', number, trading_day, trades, tuple(rounded_lines), next(iter(volumes), None))


def financial_summary(pages):
    """Read detailed charges and the signed liquid value. Subtotals are excluded."""
    exchange_charges = {'taxa de liquidacao', 'taxa de registro', 'emolumentos',
                        'taxa a.n.a.', 'taxa de transf. de ativos', 'taxa de termo/opcoes'}
    charges = exchange_charges | {'taxa de corretagem', 'corretagem', 'taxa operacional',
        'outras bovespa', 'iss*(sao paulo)', 'execucao', 'taxa de custodia', 'impostos', 'iss', 'i.s.s.', 'outros', 'outras', 'total custos / despesas'}
    seen = {}
    subtotals = {}
    liquid = None
    day_trade_irrf = None
    money = r'(?:[0-9]{1,3}(?:\.[0-9]{3})+|[0-9]+),[0-9]{2}'
    labels = '|'.join(re.escape(label) for label in sorted(charges,key=len,reverse=True))
    labels += rf'|irrf|i\.r\.r\.f\.(?: s/ operacoes, base r\$\s*{money})?'
    for page in pages:
        for text in page.splitlines():
            line = ' '.join(fold(text).split())
            subtotal = re.search(rf'(valor liquido das operacoes|total cblc|total bovespa / soma|total corretagem / despesas)\s+({money})\s+([dc])$',line)
            if subtotal:
                key, amount, direction = subtotal.groups()
                if key in subtotals:
                    raise ValueError('Subtotal impresso repetido na nota.')
                subtotals[key] = cents_from_text(amount) * (-1 if direction=='d' else 1)
            projection = re.search(rf'\birrf day trade:\s*base r\$\s*[-+]?\s*{money}\s+projecao r\$\s*({money})(?![\d.,])', line)
            if projection:
                if day_trade_irrf is not None:
                    raise ValueError('Mais de uma projeção de IRRF de day trade na nota.')
                day_trade_irrf = cents_from_text(projection[1])
            net = re.search(rf'\bliquido para(?: o dia)? (\d{{2}}/\d{{2}}/\d{{4}}) (?:r\$ )?({money}) ([dc])$', line)
            if net:
                if liquid is not None:
                    raise ValueError('Mais de um líquido foi encontrado. Confira a nota.')
                try:
                    day = datetime.strptime(net[1], '%d/%m/%Y').date().isoformat()
                except ValueError:
                    raise ValueError('A data de liquidação da nota é inválida.') from None
                liquid = (day, cents_from_text(net[2]) * (-1 if net[3] == 'd' else 1))
                continue
            cost = re.search(rf'(?<![\w.])({labels}):? (?:r\$ )?({money})(?: ([dc]))?$', line)
            if not cost:
                continue
            label, value, direction = cost.groups()
            if label == 'irrf' or label.startswith('i.r.r.f.'):
                label = 'irrf'
            elif label in ('iss','i.s.s.'):
                label = 'iss'
            elif label in ('taxa de corretagem','corretagem','taxa operacional'):
                label = 'corretagem'
            if label in seen and seen[label] == cents_from_text(value) == 0:
                continue
            if label in seen or (direction == 'c' and cents_from_text(value)):
                raise ValueError('Taxa ou retenção ambígua no resumo financeiro.')
            seen[label] = cents_from_text(value)
    if liquid is None:
        raise ValueError('Não foi localizado o líquido com a data de liquidação no resumo da nota.')
    withholding = seen.pop('irrf', 0)
    total_costs = seen.pop('total custos / despesas', None)
    fees = sum(seen.values())
    operational = sum(value for name, value in seen.items() if name not in exchange_charges)
    if total_costs is not None and total_costs not in (fees, fees + withholding, operational, operational + withholding):
        raise ValueError('Os componentes identificados divergem do total de despesas da nota.')
    summary = dict(printed_fees=seen, printed_subtotals=subtotals, settlement_day=liquid[0], reported_net_cents=liquid[1], fees_cents=fees,
                   withholding_cents=withholding + (day_trade_irrf or 0))
    if day_trade_irrf is not None:
        summary['day_trade_irrf_cents'] = day_trade_irrf
    return summary


def cents_from_text(value):
    digits = value.replace('.', '').replace(',', '')
    if len(digits) > 15:
        raise ValueError('O valor do resumo excede o limite desta conferência.')
    return int(digits)


def parse_cash_trades(pages, *, rounded_lines=None, trading_day=None):
    """Preserve row identity and flags. Decline partial reads of unsupported trades."""
    trades = []
    for page_index, page in enumerate(pages, start=1):
        in_trades = False
        lines = page.splitlines()
        average_column = False
        for line_index, line in enumerate(lines, start=1):
            line = line.strip()
            label = fold(line)
            if label == 'bm&f - deposito':
                raise ValueError(f'Página {page_index}. Nota de futuros BM&F identificada. Selecione uma nota à vista ou de opções deste PDF.')
            if label.startswith('negocios realizados') or label == 'negociacoes':
                in_trades = True
            elif label.startswith(('resumo dos negocios', 'resumo financeiro')):
                in_trades = False
            if not in_trades:
                continue
            source = f'Página {page_index}, linha {line_index}'
            if FUTURES_TRADE.match(line):
                raise ValueError(f'{source}. A nota contém contratos futuros. Separe a nota de operações à vista e opções para importar.')
            if not re.match(r'^\d+-[A-Za-z]', line):
                if all(field in label for field in ('quantidade', 'preco medio', 'valor operacao')):
                    average_column = True
                continue
            if len(line) > 1000:
                raise ValueError(f'{source}. A linha de negociação excede o tamanho permitido.')
            if line_index < len(lines):
                continuation = re.fullmatch(r'\s*(COMPRA|VENDA)(?:\s+(?:/[A-Z]+|FM|\d+,\d{2}\s+[A-Z]+))?\s*', lines[line_index], re.I)
                if continuation:
                    line = re.sub(r'(OP[CÇ][AÃ]O DE)(?=\s+\d{2}/\d{2}\b)',
                                  lambda m: m[0]+' '+continuation[1], line, count=1, flags=re.I)
            row = TRADE.fullmatch(line)
            if not row:
                if re.match(r'^\d+-BOVESPA\s+[CV]\s+EXERC(?:ICIO)?\s+OPC(?:AO)?\b', fold(line), re.IGNORECASE):
                    from option_exercise_reference import describe, ExerciseReviewRequired
                    detail=describe(line,trading_day)
                    raise ExerciseReviewRequired(f'{source}. {detail} Exercício de opção ainda não é suportado para gravação. Pule esta nota para continuar. Nenhuma operação desta nota foi importada.')
                raise ValueError(f'{source}. Mercado não suportado ou linha de negociação ilegível.')
            if any(len(row[field]) > 22 for field in ('quantity','price','total')):
                raise ValueError(f'{source}. Quantidade ou valor acima do limite desta conferência.')
            quantity = int(row['quantity'].replace('.', ''))
            price = Decimal(row['price'].replace('.', '').replace(',', '.'))
            total = Decimal(row['total'].replace('.', '').replace(',', '.'))
            if quantity > 2**53-1:
                raise ValueError(f'{source}. Quantidade acima do limite desta conferência.')
            with localcontext() as context:
                context.prec = 50
                product = quantity * price
                expected = product.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)
                # The exact average must round back to the printed price at its displayed precision.
                decimals = price.as_tuple().exponent
                half_step = Decimal('0.5').scaleb(decimals) * quantity
                rounded_average = (
                    rounded_lines is not None and total != expected and total > 0 and quantity > 1
                    and (average_column or decimals < -2)
                    and product - half_step <= total < product + half_step
                )
            if not quantity or price <= 0 or total.as_tuple().exponent != -2 or (total != expected and not rounded_average):
                raise ValueError(f'{source}. Quantidade e preço não conferem com o valor da operação.')
            if rounded_average:
                rounded_lines.append((page_index, line_index))
            side = row['side'].upper()
            if row['direction'].upper() != ('D' if side == 'C' else 'C'):
                raise ValueError(f'{source}. Débito ou crédito incompatível com compra ou venda.')
            market = fold(row['market']).rstrip('.')
            security = row['security']
            option_code = option_month = None
            if market.startswith('opcao de '):
                maturity = re.fullmatch(r'(0[1-9]|1[0-2])/([0-9]{2})\s+(.+)',security,re.IGNORECASE)
                codes = OPTION_SYMBOL.findall(maturity[3].upper() if maturity else security.upper())
                if len(codes)!=1 or not (maturity or trading_day):
                    raise ValueError(f'{source}. Código ou mês de vencimento da opção ilegível.')
                option_code, = codes
                if maturity:
                    option_month = maturity[1] + '/' + maturity[2]
                else:
                    # 07/12/2026: algumas notas XP trazem "OPCAO DE VENDA..." sem o Prazo. A letra da série
                    # (A-L compra, M-X venda) dá o mês; o ano é o do pregão ou o seguinte.
                    letter = option_code[4]
                    month = (ord(letter) - ord('A')) % 12 + 1
                    if (letter < 'M') != market.endswith('compra'):
                        raise ValueError(f'{source}. A série da opção não corresponde a compra ou venda.')
                    year, current = int(trading_day[:4]), int(trading_day[5:7])
                    option_month = f'{month:02d}/{(year + (month < current)) % 100:02d}'
                security = option_code
            trades.append(CashTrade(page_index, line_index, market, security, side, quantity, price,
                                    int(total * 100), (row['flags'] or '').upper(), option_code, option_month))

    if not trades:
        raise ValueError('Nenhuma operação reconhecida na tabela Negócios realizados.')
    return trades


