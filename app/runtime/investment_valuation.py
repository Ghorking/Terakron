"""Calculate historical asset values from registered quantities and BRL quotes."""

import json
import re
from datetime import date
from calendar import monthrange
from decimal import Decimal, ROUND_HALF_UP, localcontext


from investment_records import FUND_CLASSES, PRIVATE_TITLES, asset_class_label, asset_display_name
from investment_corporate_events import UNKNOWN_COST


TRADED_CLASSES = frozenset((*FUND_CLASSES, 'Ação', 'FII', 'FIAGRO', 'BDR', 'ETF', 'ETF de renda fixa', 'FI-Infra', 'FIP',
                            'Direito de subscrição'))
UNIT_VALUATION_CLASSES = TRADED_CLASSES | {'Tesouro Direto', 'CDB', 'Criptomoeda', 'Moeda', 'Imóvel', 'Outros ativos',
                                         'PGBL', 'VGBL', 'COE', 'Ação no exterior', *PRIVATE_TITLES}
INCOMPLETE_HISTORY_REASON = ('Quantidade negativa: há vendas sem saldo inicial ou compras suficientes no histórico. '
                             'Informe o saldo inicial ou as compras anteriores; a posição fica fora do total.')


def registered_securities(db):
    identifiers = {}
    for identity, name, kind in db.execute('SELECT id,name,kind FROM investment_assets'):
        if kind in TRADED_CLASSES:
            identifiers[('@asset',identity)]={(identity,kind,name)}
            identifiers.setdefault(name.strip().casefold(),set()).add((identity,kind,name))
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        for identity,ticker,kind,name in db.execute("SELECT a.id,i.value,a.kind,a.name FROM investment_asset_identifiers i JOIN investment_assets a ON a.id=i.asset WHERE i.field='ticker'"):
            if kind in TRADED_CLASSES:
                identifiers.setdefault(ticker.strip().casefold(),set()).add((identity,kind,name))
    return identifiers


def match_security(trade,identifiers):
    if trade.get('option_month') or trade.get('market') not in ('vista','fracionario'):
        return None
    if trade.get('asset_id'):
        key=('@asset',trade['asset_id'])
        values=identifiers.get(key,set())
        return next(iter(values)) if len(values)==1 else None
    matches=identifiers.get(trade['security'].strip().casefold(),set())
    if not matches:
        words=re.findall(r'(?<![A-Z0-9])[A-Z]{4}[0-9]{1,2}F?(?![A-Z0-9])',trade['security'].upper())
        for word in words:
            if trade['market']=='fracionario':
                word=word.removesuffix('F')
            matches=matches | identifiers.get(word.casefold(),set())
    if len(matches)!=1:
        return None
    return next(iter(matches))


def note_deltas(db, end, account_id=None, asset_id=None, *, include_costs=True):
    """Map confirmed spot trades to an unambiguous registered security."""
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('investment_assets','investment_notes','investment_asset_identifiers')")}
    if not {'investment_assets', 'investment_notes'} <= tables:
        return []
    from investment_notes import classified_trades
    identifiers = registered_securities(db)
    by_day = {}
    from investment_note_actions import active_note
    active = active_note(db)
    for account,day,trades in db.execute(f"SELECT account_id,trading_day,trades_json FROM investment_notes WHERE {active} AND trading_day<=? AND (? IS NULL OR account_id=?)",(end,account_id,account_id)):
        for trade in json.loads(trades):
            match=match_security(trade,identifiers)
            if match is None:
                continue
            identity,kind,name=match
            if asset_id is not None and asset_id!=identity:
                continue
            key=(day,account,identity,kind,name)
            delta, bought, sold, paid = by_day.get(key,(0,0,0,0))
            size=trade['quantity']
            if trade.get('day_trade_quantity'):
                regular = classified_trades([trade])['regular']
                if not regular:
                    continue
                trade, = regular
                size=trade['quantity']
            if trade['side']=='C':
                bought+=size
                paid += trade['gross_cents'] + (trade.get('fee_cents', 0) if include_costs else 0)
            else:
                sold+=size
            by_day[key]=(bought-sold,bought,sold,paid)
    return [(day,account,asset,delta,kind,name,bought,sold,paid) for (day,account,asset,kind,name),(delta,bought,sold,paid) in sorted(by_day.items())]


def monthly_balance_sheet(db, month, today):
    """Consolidate each account and each registered position once, at the same cutoff."""
    from wealth_history import WealthHistory
    balance = WealthHistory.report(db, month, today=today, start_month=month, include_account_sides=True)
    row, = balance['rows']
    long_cents = short_cents = 0
    missing = {}
    missing_names = {}
    extra = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_assets'").fetchone():
        # C02: cotações de mercado da carteira no balanço (antes em notas_balanco_cotacoes).
        point, = valuation_points(db, [row['day']], include_sides=True, market_quotes=True,
                                  recent_market=row['day'][:7] == today.isoformat()[:7])
        long_cents, short_cents = point['positive_cents'], point['negative_cents']
        missing = point['missing']
        missing_names = point['missing_names']
        extra['estimated_positions'] = point.get('estimated_positions', 0)
    assets = row['positive_cents'] + long_cents
    liabilities = -row['negative_cents'] - short_cents
    if max(assets, liabilities) > 2**53-1:
        raise ValueError('O valor do balanço excede o limite desta consulta.')
    return dict(day=row['day'], month=month, partial_month=row['partial'], accounts_count=row['accounts_count'],
                cash_assets_cents=row['positive_cents'], cash_liabilities_cents=-row['negative_cents'],
                position_assets_cents=long_cents, position_liabilities_cents=-short_cents,
                covered_assets_cents=assets, covered_liabilities_cents=liabilities,
                net_cents=assets-liabilities if row['covered'] and not missing else None,
                missing_positions=missing, missing_names=missing_names, cash_covered=row['covered'], **extra)


def monthly_valuation(db, today, asset_id=None, *, start_month=None, end_month=None, account_id=None, show_market=False):
    """Period-end values, using only positions and prices known by each cutoff."""
    def note_activity(first,last):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_notes'").fetchone():
            return [], dict(count=0,net=0,fees=0)
        from investment_note_actions import active_note
        active = active_note(db)
        totals=db.execute(f"SELECT count(*),coalesce(sum(net_cents),0),coalesce(sum(fees_cents),0) FROM investment_notes WHERE {active} AND trading_day BETWEEN ? AND ? AND (? IS NULL OR account_id=?)",(first,last,account_id,account_id)).fetchone()
        rows=db.execute(f'''SELECT id, number, trading_day, net_cents, fees_cents, settlement_day FROM investment_notes WHERE {active} AND trading_day BETWEEN ? AND ? AND (? IS NULL OR account_id=?) ORDER BY trading_day DESC,id DESC LIMIT 51''',(first,last,account_id,account_id))
        return [dict(zip(('id','number','day','net','fees','settlement'),row)) for row in rows], dict(zip(("count","net","fees"),totals))

    def month_index(value):
        try:
            parsed = date.fromisoformat(value + '-01')
            if parsed.isoformat()[:7] != value:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError('Informe um mês válido para a consulta.') from None
        return parsed.year * 12 + parsed.month - 1

    current = today.year * 12 + today.month - 1
    last = month_index(end_month) if end_month is not None else current
    first = month_index(start_month) if start_month is not None else max(12, last - 11)
    if not first <= last <= current or last - first >= 120:
        raise ValueError('Escolha até 120 meses em ordem, terminando até o mês atual.')
    days = []
    for index in range(first, last + 1):
        year, month_index = divmod(index, 12)
        month = month_index + 1
        days.append(min(today, date(year, month, monthrange(year, month)[1])).isoformat())
    notes,activity = note_activity(days[0][:7]+'-01',days[-1]) if len(days)==1 and asset_id is None else ([],None)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_assets'").fetchone():
        return {'assets': [], 'points': [], 'portfolios': [], 'first_position_month': None, 'notes': notes, 'activity': activity}
    portfolios = [dict(id=identity, name=name) for identity,name in db.execute('''
        SELECT a.id, COALESCE(p.name,a.name) FROM accounts a
        LEFT JOIN investment_portfolios p ON p.account=a.id
        WHERE p.account IS NOT NULL OR EXISTS (SELECT 1 FROM investment_positions q WHERE q.account=a.id)
        ORDER BY 2 COLLATE NOCASE,a.id
        ''')]
    first_position_day = db.execute('SELECT min(day) FROM investment_positions').fetchone()[0]
    assets = [dict(id=identity,name=asset_display_name(kind,name)) for identity,name,kind in db.execute('''
        SELECT a.id,a.name,a.kind FROM investment_assets a
        WHERE a.id IN (SELECT p.asset FROM investment_positions p WHERE p.day<=?
                       AND (? IS NULL OR p.account=?))
        ORDER BY a.name COLLATE NOCASE,a.id
        ''',(days[-1],account_id,account_id))]
    changes = note_deltas(db,days[-1],account_id,asset_id)
    if changes:
        first_position_day = min(first_position_day or days[-1],changes[0][0])
        known={item['id'] for item in assets}
        accounts={item['id'] for item in portfolios}
        for _,account,identity,_,_,name,*_rest in changes:
            if identity not in known:
                assets.append(dict(id=identity,name=name)); known.add(identity)
            if account not in accounts:
                label=db.execute('SELECT name FROM accounts WHERE id=?',(account,)).fetchone()
                if label:
                    portfolios.append(dict(id=account,name=label[0])); accounts.add(account)
    selected_without_position = None
    if asset_id is not None and all(asset['id'] != asset_id for asset in assets):
        selected_without_position = db.execute('SELECT kind,name FROM investment_assets WHERE id=?',
                                               (asset_id,)).fetchone()
        if not selected_without_position:
            raise ValueError('Ativo não encontrado.')
        assets.append(dict(id=asset_id, name=asset_display_name(*selected_without_position)))
    from investment_nicknames import attach as attach_nicknames  # 1.0089 r6: apelido na Carteira
    attach_nicknames(db, assets)
    points = valuation_points(db, days, asset_id=asset_id, account_id=account_id, include_holdings=len(days)==1, changes=changes,
                              market_quotes=show_market and len(days)==1, recent_market=days[-1][:7]==today.isoformat()[:7]) if assets and not selected_without_position else []
    if any(abs(point['covered_cents'] or 0) > 2**53-1 for point in points):
        raise ValueError('O valor das posições excede o limite desta consulta.')
    return dict(notes=notes, activity=activity, assets=assets, points=points, portfolios=portfolios,
                first_position_month=first_position_day[:7] if first_position_day else None)


def position_events(db, end, account_id=None, asset_id=None, changes=None, *, excluded_entry=None,
                    corporate_cutoff=None, corporate_depth=0, include_costs=True):
    """Position changes, closing snapshots and manual exits in event order."""
    has_costs = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_position_costs'").fetchone()
    cost_by_position = {}
    if has_costs:
        cost_by_position = {(account, asset, day): Decimal(price) for account, asset, day, price in db.execute(
            '''SELECT account,asset,day,average_price FROM investment_position_costs
               WHERE day<=? AND (? IS NULL OR account=?) AND (? IS NULL OR asset=?)''',
            (end,account_id,account_id,asset_id,asset_id))}
    application_costs = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_fund_applications'").fetchone():
        application_costs = {(account,asset,day): Decimal(cents) for account,asset,day,cents in db.execute(
            '''SELECT account,asset,day,invested_cents FROM investment_fund_applications
               WHERE day<=? AND (? IS NULL OR account=?) AND (? IS NULL OR asset=?)''',
            (end,account_id,account_id,asset_id,asset_id))}
    canceled = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_operation_reversals'").fetchone():
        canceled = {row[0] for row in db.execute('SELECT entry_id FROM investment_operation_reversals')}
    if excluded_entry is not None:
        canceled.add(excluded_entry)
    applications = {}
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_fund_debits'").fetchone():
        applications = {(account,asset,day):entry for account,asset,day,entry in db.execute(
            '''SELECT account,asset,day,entry_id FROM investment_fund_debits
               WHERE day<=? AND (? IS NULL OR account=?) AND (? IS NULL OR asset=?)''',
            (end,account_id,account_id,asset_id,asset_id))}
    cash_only = set()
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_receipt_terms'").fetchone():
        cash_only = set(db.execute('''SELECT account,asset,day FROM investment_receipt_terms
            WHERE day<=? AND (? IS NULL OR account=?) AND (? IS NULL OR asset=?)
              AND json_extract(terms,'$.debit_kind') IN ('margin','adjustment','fees')''',
            (end,account_id,account_id,asset_id,asset_id)))
    snapshots = db.execute('''
        SELECT p.day,p.account,p.asset,p.quantity,a.kind,a.name
        FROM investment_positions p JOIN investment_assets a ON a.id=p.asset
        WHERE p.day<=? AND (? IS NULL OR p.account=?) AND (? IS NULL OR p.asset=?)
        ORDER BY p.day,p.account,p.asset
        ''',(end, account_id, account_id, asset_id, asset_id))
    if changes is None:
        changes=note_deltas(db,end,account_id,asset_id,include_costs=include_costs)
    # A manually recorded closing position includes every trade on that day.
    # Rebuild from the latest opening snapshot and subsequent executions.
    events=[]
    for d,acc,asset,q,kind,name in snapshots:
        name, kind = asset_display_name(kind,name), asset_class_label(kind)
        key=acc,asset,d
        if applications.get(key) in canceled:
            continue
        if key in applications and key in application_costs:
            events.append((d,0,acc,asset,q,kind,name,Decimal(q),0,None if key in cash_only else application_costs[key]))
        else:
            events.append((d,1,acc,asset,q,kind,name,0,0,0))
    events.extend((d,0,acc,asset,q,kind,name,b,s,p) for d,acc,asset,q,kind,name,b,s,p in changes)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_disposals'").fetchone():
        for day, account, asset, quantity, kind, name, entry in db.execute('''
            SELECT d.day,d.account,d.asset,d.quantity,a.kind,a.name,d.entry_id
            FROM investment_disposals d JOIN investment_assets a ON a.id=d.asset
            WHERE d.day<=? AND (? IS NULL OR d.account=?) AND (? IS NULL OR d.asset=?)
            ORDER BY d.day,d.id''',(end,account_id,account_id,asset_id,asset_id)):
            if entry in canceled:
                continue
            units=Decimal(quantity)
            name, kind = asset_display_name(kind,name), asset_class_label(kind)
            events.append((day,2,account,asset,-units,kind,name,0,units,0))
    from investment_corporate_events import resolve as corporate_events
    events.extend(corporate_events(db,end,account_id,asset_id,corporate_cutoff,corporate_depth,include_costs=include_costs))
    return sorted(events,key=lambda event:event[:4]), cost_by_position, application_costs


def valuation_points(db, days, *, account_id=None, asset_id=None, include_sides=False, include_holdings=False, changes=None,
                     market_quotes=False, recent_market=False, historical_market=False,
                     corporate_cutoff=None, corporate_depth=0, include_costs=True):
    """Return a point for each requested date without using future quotes."""
    if not days:
        return []
    if (len(days) > 120 or days != sorted(set(days))
            or any(date.fromisoformat(day).isoformat() != day for day in days)):
        raise ValueError('Informe até 120 datas distintas em ordem crescente.')
    events, cost_by_position, application_costs=position_events(db,days[-1],account_id,asset_id,changes,
        corporate_cutoff=corporate_cutoff,corporate_depth=corporate_depth,include_costs=include_costs)
    positions=iter(events)
    quote_rows = db.execute('''
        SELECT q.day,q.asset,q.price,q.source
        FROM investment_quotes q
        WHERE q.day<=? AND (? IS NULL OR q.asset=?) AND q.asset IN (SELECT value FROM json_each(?))
          AND (q.day>=? OR q.day=(SELECT MAX(prior.day) FROM investment_quotes prior
               WHERE prior.asset=q.asset AND prior.day<?))
        ''',(days[-1], asset_id, asset_id, json.dumps(sorted({event[3] for event in events})), days[0], days[0]))
    if market_quotes:
        from b3_closing_quotes import price_rows
        quantities = {}
        for _, rank, account, asset, size, kind, *_ in events:
            key = account, asset
            quantities[key] = Decimal(size) + (0 if rank==1 else quantities.get(key, 0))
        active = ({event[3] for event in events} if historical_market else
                  {asset for (_,asset),size in quantities.items() if size})
        official = price_rows(db, days[-1], active, recent=recent_market,
                              history_from=days[0] if historical_market else None)
        by_day = {(day,asset):(day,asset,price,source) for day,asset,price,source in official}
        by_day.update({(day,asset):(day,asset,price,source) for day,asset,price,source in quote_rows})
        quote_rows = by_day.values()
    if market_quotes:
        from investment_cdb_valuation import CdbValuation
        cdb_valuation = CdbValuation(db, date.fromisoformat(days[-1]) if historical_market else None)
    quotes = iter(sorted(quote_rows))
    position = next(positions, None)
    quote = next(quotes, None)
    basis = {}
    basis_reasons = {}
    holdings = {}
    prices = {}
    asset_names = {}
    points = []
    with localcontext() as context:
        context.prec = 60
        for day in days:
            while position and position[0] <= day:
                _, rank, account, asset, quantity, kind, name, bought, sold, paid = position
                snapshot = rank==1
                key = (account,asset)
                previous = holdings.get(key,(Decimal(0),kind))[0]
                previous_cost = basis.get(key,Decimal(0))
                if snapshot:
                    # Opening balances carry no acquisition cost in the legacy schema.
                    opening_price = cost_by_position.get((account,asset,position[0]))
                    invested = application_costs.get((account,asset,position[0]))
                    if invested is not None:
                        basis[key] = invested
                        basis_reasons.pop(key, None)
                    elif opening_price is not None:
                        basis[key] = Decimal(quantity) * opening_price * 100
                        basis_reasons.pop(key, None)
                    elif previous != Decimal(quantity):
                        basis[key] = None
                        basis_reasons[key] = 'A posição inicial foi registrada sem custo de aquisição.'
                elif paid is UNKNOWN_COST:
                    basis[key] = None
                    basis_reasons[key] = 'O evento trouxe a posição de um ativo ou conta sem custo apurado.'
                elif paid is None:
                    basis[key] = None
                    basis_reasons[key] = 'O débito informado é margem, ajuste ou taxa do contrato.'
                elif previous < 0 or sold > previous:
                    basis[key] = None
                    basis_reasons[key] = 'Há vendas sem saldo inicial ou compras suficientes no histórico.'
                elif bought and sold:
                    basis[key] = None
                    basis_reasons[key] = 'Compras e vendas no mesmo pregão requerem conferência do custo.'
                elif previous_cost is None:
                    basis[key] = None
                elif sold:
                    basis[key] = previous_cost * (previous-sold) / previous
                else:
                    basis[key] = previous_cost + paid
                if not snapshot:
                    quantity=holdings.get((account,asset),(Decimal(0),kind))[0]+Decimal(quantity)
                holdings[account,asset] = (Decimal(quantity), kind)
                if not Decimal(quantity):
                    basis[key] = Decimal(0)
                    basis_reasons.pop(key, None)
                if include_sides:
                    asset_names[asset] = name
                position = next(positions, None)
            while quote and quote[0] <= day:
                quote_day, asset, price, source = quote
                prices[asset] = (Decimal(price), quote_day, source)
                quote = next(quotes, None)
            value = Decimal(0)
            positive = Decimal(0)
            missing = {}
            used = {}
            details = []
            estimated_positions = 0
            for (account, asset), (quantity, kind) in holdings.items():
                if not quantity:
                    continue
                market_value = None
                calculation = None
                value_reason = None
                if kind not in UNIT_VALUATION_CLASSES:
                    missing[asset] = 'Multiplicador do contrato indisponível'
                elif quantity < 0:
                    # Estes ativos não admitem posição vendida no controle pessoal:
                    # saldo negativo indica histórico incompleto e não entra no total.
                    value_reason = INCOMPLETE_HISTORY_REASON
                    missing[asset] = value_reason
                elif asset in prices:
                    price, quote_day, source = prices[asset]
                    market_value = quantity * price
                    used[asset] = dict(day=quote_day, source=source)
                elif market_quotes and kind=='Outros ativos':
                    from investment_other_valuation import estimate_other
                    estimate = estimate_other(db,account,asset,day,quantity,basis.get((account,asset)),
                                              date.fromisoformat(days[-1]) if historical_market else None)
                    if estimate is not None:
                        cents,through = estimate
                        market_value = Decimal(cents).scaleb(-2)
                        calculation = dict(day=day,accrual_through=through,source='Condições do comprovante · estimativa bruta')
                        estimated_positions += 1
                    else:
                        value_reason = 'Sem cotação ou dados suficientes para corrigir o ativo até a data'
                        missing[asset] = value_reason
                elif market_quotes and kind=='CDB':
                    from investment_cdb_valuation import SOURCE
                    estimate = cdb_valuation.position(account,asset,day,quantity,basis.get((account,asset)))
                    if estimate:
                        cents, index_day = estimate
                        market_value = Decimal(cents).scaleb(-2)
                        calculation = dict(day=day,index_day=index_day,source=SOURCE)
                        estimated_positions += 1
                    else:
                        value_reason = 'Sem cotação ou dados suficientes para estimar o CDB até a data'
                        missing[asset] = value_reason
                else:
                    missing[asset] = 'Sem cotação até a data'
                if market_value is not None:
                    value += market_value
                    if include_sides and market_value>0:
                        positive += market_value
                if include_holdings:
                    row_cents = None if market_value is None else int((market_value*100).to_integral_value(rounding=ROUND_HALF_UP))
                    cost=basis.get((account,asset))
                    detail = dict(account=account,asset=asset,quantity=str(quantity),cents=row_cents,
                                  cost_cents=None if cost is None else int(cost.to_integral_value(rounding=ROUND_HALF_UP)))
                    if market_quotes:
                        detail.update(unit_price=str(prices[asset][0]) if market_value is not None and calculation is None else None,
                                      cost_reason=basis_reasons.get((account,asset)))
                        if calculation:
                            detail['estimated_value'] = calculation
                        if value_reason:
                            detail['value_reason'] = value_reason
                    details.append(detail)
            cents = int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))
            open_costs = [basis.get(key) for key, (size, _) in holdings.items() if size > 0]
            cost_total = (None if not open_costs or any(cost is None for cost in open_costs)
                          else int(sum(open_costs, Decimal(0)).to_integral_value(rounding=ROUND_HALF_UP)))
            points.append(dict(day=day, cents=cents if holdings and not missing else None,
                               covered_cents=cents if holdings else None, missing=missing, quotes=used,
                               cost_cents=cost_total))
            if estimated_positions:
                points[-1]['estimated_positions'] = estimated_positions
            if include_holdings:
                points[-1]["holdings"] = details
            if include_sides:
                positive_cents = int((positive * 100).to_integral_value(rounding=ROUND_HALF_UP))
                points[-1].update(positive_cents=positive_cents, negative_cents=cents-positive_cents,
                                  missing_names={asset:asset_names[asset] for asset in missing})
    return points


