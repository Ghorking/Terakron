"""Imposto de renda dos investimentos (Em teste, r78).

Apuração mensal de renda variável pelo custo médio, com isenção de R$ 20 mil em ações,
day trade, prejuízos a compensar por regime, IRRF e DARF 6015, e relatório anual com bens
e direitos, rendimentos isentos e tributação exclusiva. r79: grava só os ajustes manuais de cada mês
(investment_tax_months) e não substitui o programa da Receita Federal.
"""
import json
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

EXEMPT_LIMIT = 2_000_000          # R$ 20.000,00 em vendas de ações no mês
DARF_MINIMUM = 1_000              # R$ 10,00
RATES = {'comum': Decimal('0.15'), 'fii': Decimal('0.20'), 'daytrade': Decimal('0.20')}
POOL = {'Ação': 'comum', 'ETF': 'comum', 'BDR': 'comum', 'FII': 'fii', 'FIAGRO': 'fii'}
POOL_LABELS = {'comum': 'Operações comuns (ações, ETF e BDR)', 'fii': 'Fundos imobiliários (FII e Fiagro)',
               'daytrade': 'Day trade'}
OUT_OF_SCOPE = {'Opção', 'Mercado futuro', 'Contrato a termo', 'Derivativo', 'Direito de subscrição',
                'Ação no exterior', 'Criptomoeda', 'Moeda'}
GOODS = {'Ação': ('03', '01', 'Ações'), 'FII': ('07', '03', 'Fundos imobiliários')}
MONTHS = ('janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto',
          'setembro', 'outubro', 'novembro', 'dezembro')


def cents(value):
    return int(Decimal(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def last_business_day(year, month):
    day = date(year, month, monthrange(year, month)[1])
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def _exists(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def collect(db, end, account=None, *, asset_id=None):
    """Operações em ordem: posições informadas, aplicações, notas, resgates e eventos corporativos."""
    from investment_valuation import position_events, registered_securities, match_security
    from investment_records import asset_display_name, asset_class_label
    events, cost_by_position, application_costs = position_events(db, end, account, asset_id, changes=[])
    ops = []
    from collections import defaultdict, deque
    proceeds = defaultdict(deque)
    if _exists(db, 'investment_disposals'):
        reversed_entries = {r[0] for r in db.execute('SELECT entry_id FROM investment_operation_reversals')} if (
            _exists(db, 'investment_operation_reversals')) else set()
        for day, acc, asset, value, entry in db.execute(
                'SELECT day,account,asset,cents,entry_id FROM investment_disposals WHERE day<=? AND (? IS NULL OR account=?) '
                'AND (? IS NULL OR asset=?) ORDER BY day,id',
                (end, account, account, asset_id, asset_id)):
            if entry not in reversed_entries:
                proceeds[(day, acc, asset)].append(value)
    for event in events:
        day, rank, acc, asset, quantity, kind, name, bought, sold, paid = event
        if asset_id is not None and asset != asset_id:
            continue
        base = dict(day=day, account=acc, asset=asset, kind=kind, name=name)
        if rank == 1:
            price = cost_by_position.get((acc, asset, day))
            ops.append(dict(base, op='snapshot', quantity=Decimal(str(quantity)),
                            cost=None if price is None else cents(Decimal(str(quantity)) * price * 100)))
        elif rank == 2:
            key = (day, acc, asset)
            ops.append(dict(base, op='sell', quantity=Decimal(str(sold)), proceeds=proceeds[key].popleft() if proceeds[key] else None, fees=0,
                            source='resgate'))
        else:
            unknown = not isinstance(paid, (int, Decimal)) and paid is not None
            ops.append(dict(base, op='adjust', bought=Decimal(str(bought)), sold=Decimal(str(sold)),
                            delta=Decimal(str(quantity)), paid=None if unknown or paid is None else Decimal(paid), late=rank == 3))
    if _exists(db, 'investment_notes') and _exists(db, 'investment_assets'):
        from investment_note_actions import active_note
        from investment_notes import classified_trades
        identifiers = registered_securities(db)
        active = active_note(db)
        for ident, number, acc, day, raw in db.execute(
                f'SELECT id,number,account_id,trading_day,trades_json FROM investment_notes WHERE {active} '
                'AND trading_day<=? AND (? IS NULL OR account_id=?) ORDER BY trading_day,id', (end, account, account)):
            daytrade = {}
            for trade in json.loads(raw):
                match = match_security(trade, identifiers)
                if asset_id is not None and (match is None or match[0] != asset_id):
                    continue
                if match is None:
                    other_market = trade.get('option_month') or trade.get('market') not in ('vista', 'fracionario')
                    ops.append(dict(day=day, account=acc, asset=None, kind='', name=trade.get('security', ''),
                                    op='unmatched', note=number, reason='opção ou outro mercado fica fora da apuração automática'
                                    if other_market else 'não está vinculado a um ativo cadastrado'))
                    continue
                identity, kind, name = match
                kind, name = asset_class_label(kind), asset_display_name(kind, name)
                # Older confirmed notes may retain the gross amount without a printed unit price.
                groups = classified_trades([dict(trade, unit_price=trade.get('unit_price'),
                                                  fee_cents=trade.get('fee_cents', 0))])
                for leg in groups['regular']:
                    base = dict(day=day, account=acc, asset=identity, kind=kind, name=name, note=number)
                    fee = leg.get('fee_cents', 0)
                    if leg['side'] == 'C':
                        ops.append(dict(base, op='buy', quantity=Decimal(str(leg['quantity'])), cost=leg['gross_cents'] + fee))
                    else:
                        ops.append(dict(base, op='sell', quantity=Decimal(str(leg['quantity'])),
                                        proceeds=leg['gross_cents'] - fee, gross=leg['gross_cents'], fees=fee, source='nota'))
                for leg in groups['day_trade']:
                    entry = daytrade.setdefault(identity, dict(day=day, account=acc, asset=identity, kind=kind, name=name,
                                                               note=number, op='daytrade', result=0, gross=0))
                    fee = leg.get('fee_cents', 0)
                    if leg['side'] == 'C':
                        entry['result'] -= leg['gross_cents'] + fee
                    else:
                        entry['result'] += leg['gross_cents'] - fee
                        entry['gross'] += leg['gross_cents']
            ops.extend(daytrade.values())
    # A closing snapshot already includes the trades printed for the same day.
    # Manual disposals follow that snapshot, as in the portfolio valuation.
    order = {'adjust': 0, 'buy': 1, 'daytrade': 2, 'sell': 3, 'snapshot': 4, 'unmatched': 7}
    def event_order(op):
        if op.get('late'):
            return 6
        if op.get('source') == 'resgate':
            return 5
        return order[op['op']]
    ops.sort(key=lambda op: (op['day'], event_order(op)))
    return ops


def simulate(ops):
    """Custo médio por conta e ativo. Devolve vendas realizadas, day trades e posições ao fim de cada ano."""
    holdings, basis = {}, {}
    sales, trades, warnings, closing = [], [], [], {}
    names = {}
    current_year = None

    def close_year(year):
        closing[year] = {key: (holdings[key], basis.get(key), names[key]) for key in holdings if holdings[key]}

    for op in ops:
        year = int(op['day'][:4])
        if current_year is not None and year != current_year:
            for y in range(current_year, year):
                close_year(y)
        current_year = year
        if op['op'] == 'unmatched':
            warnings.append(f"Nota {op['note']}: {op['name']} · {op['reason']}.")
            continue
        key = (op['account'], op['asset'])
        names[key] = (op['name'], op['kind'])
        quantity = holdings.get(key, Decimal(0))
        cost = basis.get(key, 0)
        if op['op'] == 'snapshot':
            if op['cost'] is not None:
                basis[key] = op['cost']
            elif op['quantity'] != quantity:
                basis[key] = None
            holdings[key] = op['quantity']
        elif op['op'] == 'buy':
            holdings[key] = quantity + op['quantity']
            basis[key] = None if cost is None else cost + op['cost']
        elif op['op'] == 'adjust':
            if op['bought'] and op['paid'] is None:
                basis[key] = None
            elif op['sold'] and quantity > 0 and cost is not None:
                basis[key] = cents(Decimal(cost) * (quantity - op['sold']) / quantity)
            elif cost is not None and op['paid'] is not None:
                basis[key] = cost + cents(op['paid'])
            holdings[key] = quantity + op['delta']
        elif op['op'] == 'daytrade':
            trades.append(op)
        elif op['op'] == 'sell':
            sold = op['quantity']
            sale = dict(op)
            if quantity <= 0 or sold > quantity:
                sale['cost'] = None
                sale['reason'] = 'Venda sem saldo suficiente no histórico.'
            elif cost is None:
                sale['cost'] = None
                sale['reason'] = 'Posição sem custo de aquisição informado.'
            else:
                sale['cost'] = cents(Decimal(cost) * sold / quantity)
                basis[key] = cost - sale['cost']
            if op['proceeds'] is None:
                sale['reason'] = 'Resgate sem valor de venda.'
            sale['gain'] = None if sale['cost'] is None or op['proceeds'] is None else op['proceeds'] - sale['cost']
            sales.append(sale)
            holdings[key] = quantity - sold
        if not holdings.get(key):
            basis[key] = 0
    if current_year is not None:
        close_year(current_year)
    return sales, trades, warnings, closing


POOLS = ('comum', 'daytrade', 'fii')
ADJUSTABLE = ('losses', 'irrf_extra', 'irrf_balance')
KIND_LABELS = {'Ação': 'Ações', 'BDR': 'BDRs', 'ETF': 'ETFs', 'FII': 'FIIs', 'FIAGRO': 'Fiagros'}


def _irrf_month(value):
    """Aceita {'comum','fii','daytrade'} ou o formato anterior {'regular','day_trade'}."""
    value = value or {}
    if 'regular' in value or 'day_trade' in value:
        return {'comum': value.get('regular', 0), 'fii': 0, 'daytrade': value.get('day_trade', 0)}
    return {pool: value.get(pool, 0) for pool in POOLS}


def clean_adjustments(raw):
    """Valida os ajustes manuais de um mês (valores em centavos, não negativos)."""
    data = json.loads(raw) if isinstance(raw, str) else (raw or {})
    if not isinstance(data, dict):
        raise ValueError('Confira os ajustes da apuração.')
    clean = {}
    for key, value in data.items():
        pool, _, field = key.partition('.')
        valid = (pool in POOLS and field in ADJUSTABLE) or key in ('penalty', 'interest')
        if not valid:
            raise ValueError('Confira os ajustes da apuração.')
        if value is None or value == '':
            continue
        if type(value) is not int or value < 0 or value > 10**13:
            raise ValueError('Informe valores em reais, sem sinal negativo.')
        clean[key] = value
    return clean


def assess(year, sales, trades, irrf, carry=None, adjustments=None):
    """Aplica isenção, compensação de prejuízos, IRRF, ajustes manuais e mínimo do DARF, mês a mês."""
    losses = dict(carry or {pool: 0 for pool in POOLS})
    for pool in POOLS:
        losses.setdefault(pool, 0)
    credit = {pool: 0 for pool in POOLS}
    adjustments = adjustments or {}
    pending = 0
    months = []
    for month in range(1, 13):
        prefix = f'{year:04d}-{month:02d}'
        saved = prefix in adjustments
        adjust = adjustments.get(prefix, {})
        month_sales = [s for s in sales if s['day'].startswith(prefix)]
        month_trades = [t for t in trades if t['day'].startswith(prefix)]
        stock_sales = sum(s.get('gross', s['proceeds'] or 0) for s in month_sales if s['kind'] == 'Ação')
        exempt = stock_sales <= EXEMPT_LIMIT
        results = {pool: 0 for pool in POOLS}
        by_kind = {pool: {} for pool in POOLS}
        for trade in month_trades:
            results['daytrade'] += trade['result']
            label = KIND_LABELS.get(trade['kind'], trade['kind'] or 'Outros')
            by_kind['daytrade'][label] = by_kind['daytrade'].get(label, 0) + trade['result']
        exempt_gain = 0
        uncovered, outside = [], []
        for sale in month_sales:
            pool = POOL.get(sale['kind'])
            if pool is None:
                if sale['kind'] in OUT_OF_SCOPE:
                    outside.append(sale)
                continue
            if sale['gain'] is None:
                uncovered.append(sale)
                continue
            label = KIND_LABELS.get(sale['kind'], sale['kind'])
            by_kind[pool][label] = by_kind[pool].get(label, 0) + sale['gain']
            if sale['kind'] == 'Ação' and exempt and sale['gain'] > 0:
                exempt_gain += sale['gain']
                continue
            results[pool] += sale['gain']
        withheld = _irrf_month(irrf.get(prefix))
        rows = {}
        month_tax = 0
        deducted = 0
        for pool in POOLS:
            if f'{pool}.losses' in adjust:
                losses[pool] = adjust[f'{pool}.losses']
            if f'{pool}.irrf_balance' in adjust:
                credit[pool] = adjust[f'{pool}.irrf_balance']
            losses_before, balance_before = losses[pool], credit[pool]
            result = results[pool]
            used = 0
            if result > 0 and losses[pool]:
                used = min(result, losses[pool])
                losses[pool] -= used
            elif result < 0:
                losses[pool] -= result
            base = max(result - used, 0)
            tax = cents(Decimal(base) * RATES[pool])
            extra = adjust.get(f'{pool}.irrf_extra', 0)
            credit[pool] += withheld[pool] + extra
            take = min(tax, credit[pool])
            credit[pool] -= take
            deducted += take
            month_tax += tax
            rows[pool] = dict(result=result, by_kind=by_kind[pool], losses_before=losses_before, compensated=used,
                              base=base, rate=float(RATES[pool] * 100), tax=tax, irrf_note=withheld[pool],
                              irrf_extra=extra, irrf_balance=balance_before, irrf=take, irrf_left=credit[pool],
                              loss_balance=losses[pool])
        due = month_tax - deducted + pending
        payable = due >= DARF_MINIMUM
        following = (month % 12) + 1, year + (month == 12)
        penalty, interest = adjust.get('penalty', 0), adjust.get('interest', 0)
        months.append(dict(
            month=prefix, label=f'{MONTHS[month - 1].capitalize()} {year}', stock_sales=stock_sales, exempt=exempt,
            exempt_gain=exempt_gain, pools=rows, tax=month_tax, irrf=deducted, carried_in=pending,
            due=due if payable else 0, accumulated=0 if payable else due, penalty=penalty, interest=interest,
            total=(due if payable else 0) + penalty + interest, saved=saved, adjustments=adjust,
            period_end=date(year, month, monthrange(year, month)[1]).isoformat(),
            due_day=last_business_day(following[1], following[0]).isoformat(),
            darf=dict(code='6015', due_day=last_business_day(following[1], following[0]).isoformat()) if payable else None,
            operations=len(month_sales) + len(month_trades),
            sales=[dict(day=s['day'], name=s['name'], kind=s['kind'], quantity=str(s['quantity']),
                        proceeds=s['proceeds'], cost=s['cost'], gain=s['gain'], source=s.get('source', ''),
                        note=s.get('note'), reason=s.get('reason', '')) for s in month_sales],
            day_trades=[dict(day=t['day'], name=t['name'], kind=t['kind'], result=t['result'], note=t.get('note'))
                        for t in month_trades],
            uncovered=[dict(day=s['day'], name=s['name'], reason=s.get('reason', '')) for s in uncovered],
            outside=[dict(day=s['day'], name=s['name'], kind=s['kind']) for s in outside]))
        pending = 0 if payable else due
    return months, losses


def load_adjustments(db):
    if not _exists(db, 'investment_tax_months'):
        return {}
    return {month: json.loads(raw) for month, raw in db.execute('SELECT month,adjustments FROM investment_tax_months')}


def save_month(db, values, actor):
    """Salva (fecha) a apuração de um mês com os ajustes manuais; remove com adjustments='remover'."""
    month = values.get('month', '')
    if not isinstance(month, str) or len(month) != 7 or not month[:4].isdigit() or month[4] != '-' or not month[5:].isdigit() \
            or not 1 <= int(month[5:]) <= 12:
        raise ValueError('Confira o mês da apuração.')
    db.execute('''CREATE TABLE IF NOT EXISTS investment_tax_months(month TEXT PRIMARY KEY, adjustments TEXT NOT NULL,
        saved_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')), actor TEXT)''')
    if values.get('adjustments') == 'remover':
        db.execute('DELETE FROM investment_tax_months WHERE month=?', (month,))
        return {'month': month, 'saved': False}
    clean = clean_adjustments(values.get('adjustments') or '{}')
    db.execute('''INSERT INTO investment_tax_months(month,adjustments,actor) VALUES(?,?,?)
        ON CONFLICT(month) DO UPDATE SET adjustments=excluded.adjustments,saved_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),
        actor=excluded.actor''', (month, json.dumps(clean, sort_keys=True), str(actor or '')))
    return {'month': month, 'saved': True, 'adjustments': clean}


GROUP_ORDER = ('Ação', 'BDR', 'ETF', 'FII', 'FIAGRO', 'FI-Infra', 'ETF de renda fixa', 'Tesouro Direto', 'CDB')


def goods(closing, year, market=None, cnpj=None):
    rows = []
    market, cnpj = market or {}, cnpj or {}
    previous, current = closing.get(year - 1, {}), closing.get(year, {})
    for key in sorted(set(previous) | set(current), key=lambda k: ((previous.get(k) or current.get(k))[2][0].lower(), k)):
        before, after = previous.get(key), current.get(key)
        name, kind = (after or before)[2]
        group = GOODS.get(kind)
        quantity = after[0] if after else Decimal(0)
        cost = 0 if after is None else after[1]
        rows.append(dict(account=key[0], asset=key[1], name=name, kind=kind, cnpj=cnpj.get(key[1]),
                         code=f'{group[0]}.{group[1]}' if group else None, group=group[2] if group else None,
                         quantity=str(quantity), previous=0 if before is None else before[1], current=cost,
                         average=None if not cost or not quantity else str((Decimal(cost) / 100 / quantity).quantize(Decimal('0.00000001'))),
                         market=market.get(key) if after else None))
    return rows


def _cnpj(db):
    if not _exists(db, 'investment_asset_identifiers'):
        return {}
    return {asset: value for asset, value in db.execute("SELECT asset,value FROM investment_asset_identifiers WHERE field='cnpj'")}


def _market(db, day, account):
    try:
        from investment_valuation import valuation_points
        point = valuation_points(db, [day], account_id=account, include_holdings=True, market_quotes=True,
                                 historical_market=True)[0]
        return {(h['account'], h['asset']): h['cents'] for h in point.get('holdings', []) if h.get('cents') is not None}
    except Exception:
        return {}


def income(db, year, account, by_payment=True):
    """Proventos do ano por tipo e ativo; isentos, tributação exclusiva e outros."""
    from investment_payouts import list_rows, KINDS
    kinds = {}
    if _exists(db, 'investment_assets'):
        from investment_records import asset_class_label
        kinds = {i: asset_class_label(k) for i, k in db.execute('SELECT id,kind FROM investment_assets')}
    cnpj = _cnpj(db)
    exempt, exclusive, other = {}, {}, {}
    accepted = ('recebido',) if by_payment else ('recebido', 'previsto')
    for row in list_rows(db, f'{year}-01-01', f'{year}-12-31', account, by_payment=by_payment):
        if row['status'] not in accepted:
            continue
        kind = kinds.get(row['asset'], '')
        payout = row['payout_type']
        if payout == 'dividend':
            target, label = exempt, 'Dividendos'
        elif payout == 'yield' and kind in ('FII', 'FIAGRO'):
            target, label = exempt, 'Proventos de FIIs e Fiagros'
        elif payout == 'jcp':
            target, label = exclusive, 'Juros sobre capital próprio'
        elif payout in ('btc', 'btc_debit'):
            target, label = other, 'Créditos de aluguel de ações (BTC)'
        else:
            target, label = other, KINDS.get(payout, payout)
        entry = target.setdefault(label, {'label': label, 'cents': 0, 'assets': {}})
        entry['cents'] += row['cents']
        item = entry['assets'].setdefault(row['asset'], {'name': row['name'], 'cnpj': cnpj.get(row['asset']), 'cents': 0})
        item['cents'] += row['cents']
    pack = lambda group: [dict(label=v['label'], cents=v['cents'],
                               assets=sorted(v['assets'].values(), key=lambda a: a['name'].lower())) for v in group.values()]
    return pack(exempt), pack(exclusive), pack(other)


def in_transit(db, year, account):
    """Proventos com data com/ex no ano e pagamento depois de 31/12 (créditos em trânsito)."""
    from investment_payouts import list_rows
    accounts = dict(db.execute('SELECT id,name FROM accounts')) if _exists(db, 'accounts') else {}
    groups = {}
    for row in list_rows(db, f'{year}-01-01', f'{year}-12-31', account, by_payment=False):
        if row['status'] in ('recebido', 'previsto') and (row.get('settlement') or '') > f'{year}-12-31':
            from investment_payouts import KINDS
            group = groups.setdefault(row['account'], {'account': accounts.get(row['account'], ''), 'cents': 0, 'items': []})
            group['cents'] += row['cents']
            group['items'].append(dict(label=KINDS.get(row['payout_type'], row['payout_type']) + ' ' + row['name'],
                                       cents=row['cents'], settlement=row['settlement']))
    return list(groups.values())


def withholding(db, year, account):
    """IRRF das notas por mês, separado em operações comuns, FII/Fiagro (proporcional às vendas) e day trade."""
    totals = {}
    if not _exists(db, 'investment_notes'):
        return totals
    from investment_note_actions import active_note
    from investment_valuation import registered_securities, match_security
    from investment_records import asset_class_label
    identifiers = registered_securities(db) if _exists(db, 'investment_assets') else {}
    active = active_note(db, 'n.id')
    has_dt = _exists(db, 'investment_note_day_trade_irrf')
    projection = 'coalesce(d.cents,0)' if has_dt else '0'
    join = 'LEFT JOIN investment_note_day_trade_irrf d ON d.note_id=n.id' if has_dt else ''
    for day, total, day_trade, raw in db.execute(
            f'SELECT n.trading_day,n.withholding_cents,{projection},n.trades_json FROM investment_notes n {join} WHERE {active} '
            'AND n.trading_day BETWEEN ? AND ? AND (? IS NULL OR n.account_id=?)',
            (f'{year}-01-01', f'{year}-12-31', account, account)):
        regular = (total or 0) - (day_trade or 0)
        fii_sales = other_sales = 0
        for trade in json.loads(raw):
            if trade.get('side') != 'V':
                continue
            match = match_security(trade, identifiers)
            kind = asset_class_label(match[1]) if match else ''
            if POOL.get(kind) == 'fii':
                fii_sales += trade.get('gross_cents', 0)
            else:
                other_sales += trade.get('gross_cents', 0)
        fii = cents(Decimal(regular) * fii_sales / (fii_sales + other_sales)) if fii_sales else 0
        month = totals.setdefault(day[:7], {pool: 0 for pool in POOLS})
        month['comum'] += regular - fii
        month['fii'] += fii
        month['daytrade'] += day_trade or 0
    return totals


def _history(db, year, account, today):
    end = min(today, date(year, 12, 31)).isoformat()
    ops = collect(db, end, account)
    sales, trades, warnings, closing = simulate(ops)
    adjustments = load_adjustments(db) if account is None else {}
    carry = {pool: 0 for pool in POOLS}
    first = min((int(o['day'][:4]) for o in ops), default=year)
    for past in range(first, year):
        _, carry = assess(past, sales, trades, withholding(db, past, account), carry, adjustments)
    months, losses = assess(year, sales, trades, withholding(db, year, account), carry, adjustments)
    return months, losses, carry, warnings, closing, first


NOTICE = ('Cálculo de conferência pelo custo médio, sem feriados no vencimento e sem opções, futuros e ativos '
          'no exterior. Confira no programa da Receita Federal antes de pagar ou declarar.')


def report(db, year, account, today):
    if year < 1900 or year > today.year:
        raise ValueError('Confira o ano.')
    months, losses, carry, warnings, closing, first = _history(db, year, account, today)
    exempt, exclusive, other = income(db, year, account)
    exempt_gains = sum(m['exempt_gain'] for m in months)
    if exempt_gains:
        exempt.append(dict(label='Ganhos líquidos em ações com vendas até R$ 20 mil no mês', cents=exempt_gains, assets=[]))
    return dict(
        year=year, first_year=min(first, year), months=months, carry_in=carry, losses=losses,
        darf_total=sum(m['due'] for m in months), pool_labels=POOL_LABELS, editable=account is None,
        goods=goods(closing, year, cnpj=_cnpj(db)), exempt=exempt, exclusive=exclusive, other=other,
        warnings=sorted(set(warnings)), notice=NOTICE)


def annual(db, year, account, today, by_payment=True):
    """Auxílio à declaração anual: bens e direitos, créditos em trânsito, rendimentos e renda variável."""
    if year < 1900 or year > today.year:
        raise ValueError('Confira o ano.')
    months, losses, carry, warnings, closing, first = _history(db, year, account, today)
    end = min(today, date(year, 12, 31)).isoformat()
    rows = goods(closing, year, _market(db, end, account), _cnpj(db))
    order = {kind: index for index, kind in enumerate(GROUP_ORDER)}
    groups = {}
    for row in rows:
        if row['quantity'] in ('0', '0E-8') and not row['previous']:
            continue
        group = groups.setdefault(row['kind'], {'kind': row['kind'], 'label': KIND_LABELS.get(row['kind'], row['kind']),
                                               'code': row['code'], 'rows': [], 'current': 0, 'market': 0})
        group['rows'].append(row)
        group['current'] += row['current'] or 0
        group['market'] += row['market'] or 0
    exempt, exclusive, other = income(db, year, account, by_payment)
    exempt_gains = sum(m['exempt_gain'] for m in months)
    if exempt_gains:
        exempt.append(dict(label='Ganhos líquidos em ações com vendas até R$ 20 mil no mês', cents=exempt_gains, assets=[]))
    summary = [dict(month=m['month'][5:], comum=m['pools']['comum']['result'], comum_irrf=m['pools']['comum']['irrf_note'],
                    daytrade=m['pools']['daytrade']['result'], daytrade_irrf=m['pools']['daytrade']['irrf_note'],
                    due=m['due'], fii=m['pools']['fii']['result'], fii_irrf=m['pools']['fii']['irrf_note'],
                    fii_due=cents(Decimal(m['pools']['fii']['tax'])) - m['pools']['fii']['irrf'],
                    exempt=m['exempt_gain']) for m in months]
    return dict(year=year, first_year=min(first, year), by_payment=by_payment, day=end,
                groups=sorted(groups.values(), key=lambda g: (order.get(g['kind'], 99), g['label'])),
                in_transit=in_transit(db, year, account), exempt=exempt, exclusive=exclusive, other=other,
                losses_before=carry, losses_after=losses, summary=summary, warnings=sorted(set(warnings)),
                notice='Auxílio à declaração anual. Confira os informes de rendimentos de cada instituição e o programa da '
                       'Receita Federal antes de declarar. Opções, futuros e ativos no exterior não entram neste cálculo.')
