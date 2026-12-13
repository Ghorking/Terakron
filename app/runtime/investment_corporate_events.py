"""Eventos corporativos e de custódia que alteram quantidade e custo das posições.

Os eventos guardam somente a regra (proporção, destino, quantidade informada). A
quantidade e o custo afetados são apurados a cada cálculo a partir do histórico
vigente até o evento, de modo que correções posteriores no histórico se refletem
sem regravar o evento.
"""
import re
from datetime import date
from decimal import Decimal, ROUND_FLOOR

from finance_validation import FinanceValidationError

TYPES = {
    'split': 'Desdobramento',
    'reverse-split': 'Grupamento',
    'bonus': 'Bonificação',
    'subscription': 'Subscrição exercida',
    'merger': 'Incorporação ou conversão',
    'transfer': 'Transferência de custódia',
    # 1.0089 r2: conversão por conta (quantidade convertida -> quantidade recebida), levando o custo proporcional.
    'conversion': 'Conversão',
}
# Eventos do emissor valem para todas as contas que têm o ativo.
ALL_ACCOUNTS = {'split', 'reverse-split', 'bonus', 'merger'}
RANK = 3  # depois das operações, posições de fechamento e vendas do mesmo dia
# Classes negociadas em unidades inteiras: frações de grupamento e bonificação vão a leilão.
WHOLE_UNIT_CLASSES = {'Ação', 'BDR', 'FII', 'FIAGRO', 'FI-Infra', 'ETF', 'ETF de renda fixa', 'Direito de subscrição'}
TABLE = 'investment_corporate_events'
OPTIONAL_FIELDS = {'event_type', 'ratio_from', 'ratio_to', 'target_asset', 'target_account', 'quantity', 'unit_cost', 'target_new'}
MAX_DEPTH = 12


class UnknownCost:
    """Custo de origem não apurado: a posição recebida fica sem custo."""

    def __repr__(self):
        return 'UNKNOWN_COST'


UNKNOWN_COST = UnknownCost()


def exists(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone())


def ensure(db):
    db.execute(f'''CREATE TABLE IF NOT EXISTS {TABLE}(
        id INTEGER PRIMARY KEY,
        event_type TEXT NOT NULL,
        account INTEGER REFERENCES accounts(id),
        asset INTEGER NOT NULL REFERENCES investment_assets(id),
        day TEXT NOT NULL,
        ratio_from TEXT,
        ratio_to TEXT,
        target_asset INTEGER REFERENCES investment_assets(id),
        target_account INTEGER REFERENCES accounts(id),
        quantity TEXT,
        unit_cost TEXT,
        description TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')


def _number(value, label, field, *, required=True, allow_zero=False):
    if value in (None, ''):
        if required:
            raise FinanceValidationError(f'{label}: preencha este campo.', field=field)
        return None
    if not isinstance(value, str):
        raise FinanceValidationError(f'{label}: informe um número.', field=field)
    compact = value.strip()
    if re.fullmatch(r'\d{1,3}(\.\d{3})+(,\d+)?', compact):
        compact = compact.replace('.', '')
    compact = compact.replace(',', '.')
    if not re.fullmatch(r'[0-9]{1,12}(\.[0-9]{1,8})?', compact):
        raise FinanceValidationError(f'{label}: informe um número com até 8 casas decimais.', field=field)
    number = Decimal(compact)
    if number < 0 or (number == 0 and not allow_zero):
        raise FinanceValidationError(f'{label}: informe um número positivo.', field=field)
    return format(number.normalize(), 'f')


def _id(value, label, field):
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,19}', value):
        value = int(value)
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        raise FinanceValidationError(f'Selecione {label}.', field=field)
    return value


def _ratio_text(a, b):
    show = lambda value: format(Decimal(value).normalize(), 'f').replace('.', ',')
    return f'{show(a)}:{show(b)}'


def _clean(value):
    value = value.normalize()
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value


def holdings_at(db, day, asset, *, account=None, cutoff=None, depth=0, include_costs=True):
    """Quantidade e custo (centavos) por conta do ativo no fim do dia, antes do evento de corte."""
    from investment_valuation import valuation_points
    point, = valuation_points(db, [day], asset_id=asset, account_id=account, include_holdings=True,
                              corporate_cutoff=cutoff, corporate_depth=depth + 1, include_costs=include_costs)
    result = {}
    for item in point.get('holdings', []):
        if item['asset'] != asset:
            continue
        result[item['account']] = (Decimal(item['quantity']), item['cost_cents'])
    return result


def save(db, v):
    kind = v.get('event_type')
    if kind not in TYPES:
        raise FinanceValidationError('Escolha o tipo de evento.', field='event_type')
    ensure(db)
    asset = _id(v.get('asset'), 'o ativo', 'asset')
    day = v['day']
    if date.fromisoformat(day) > date.today():
        raise FinanceValidationError('Informe a data do evento até hoje.', field='day')
    account = None
    if kind not in ALL_ACCOUNTS:
        account = _id(v.get('account'), 'a conta', 'account')
    ratio_from = ratio_to = target_asset = target_account = quantity = unit_cost = None
    if kind in ('split', 'reverse-split', 'bonus', 'merger', 'subscription'):
        required = kind != 'subscription'
        ratio_from = _number(v.get('ratio_from'), 'Proporção (de)', 'ratio_from', required=required)
        ratio_to = _number(v.get('ratio_to'), 'Proporção (para)', 'ratio_to', required=required)
        if kind == 'subscription' and (ratio_from is None) != (ratio_to is None):
            raise FinanceValidationError('Informe os dois lados da proporção ou deixe ambos em branco (1 para 1).',
                                         field='ratio_from')
        if kind == 'split' and Decimal(ratio_to) <= Decimal(ratio_from):
            raise FinanceValidationError('No desdobramento a quantidade aumenta: o segundo número deve ser maior.',
                                         field='ratio_to')
        if kind == 'reverse-split' and Decimal(ratio_to) >= Decimal(ratio_from):
            raise FinanceValidationError('No grupamento a quantidade diminui: o segundo número deve ser menor.',
                                         field='ratio_to')
    if kind == 'conversion':
        ratio_to = _number(v.get('ratio_to'), 'Quantidade recebida', 'ratio_to')
    if kind == 'conversion' and not v.get('target_asset') and (v.get('target_new') or '').strip():
        # 1.0089 r7: o novo código é cadastrado na hora, na mesma classe do ativo de origem.
        code = v['target_new'].strip().upper()
        if not re.fullmatch(r'[A-Z0-9]{4,12}', code):
            raise FinanceValidationError('Novo código: use de 4 a 12 letras ou números, como XPTO11.', field='target_new')
        found = db.execute('SELECT id FROM investment_assets WHERE name=? COLLATE NOCASE AND active=1', (code,)).fetchone()
        if found:
            v = dict(v, target_asset=str(found[0]))
        else:
            from investment_records import save as save_record, asset_class_label
            origin = db.execute('SELECT kind FROM investment_assets WHERE id=?', (asset,)).fetchone()
            created = save_record(db, 'asset-add', dict(name=code, asset_class=asset_class_label(origin[0]) if origin else 'Outros ativos', ticker=code))
            v = dict(v, target_asset=str(created['asset_id']))
    if kind in ('subscription', 'merger', 'conversion'):
        target_asset = _id(v.get('target_asset'), 'o ativo recebido', 'target_asset')
        if target_asset == asset:
            raise FinanceValidationError('O ativo recebido deve ser diferente do ativo de origem.', field='target_asset')
        if not db.execute('SELECT 1 FROM investment_assets WHERE id=? AND active=1', (target_asset,)).fetchone():
            raise FinanceValidationError('Selecione um ativo recebido vigente.', field='target_asset')
    if kind == 'transfer':
        target_account = _id(v.get('target_account'), 'a conta de destino', 'target_account')
        if target_account == account:
            raise FinanceValidationError('A conta de destino deve ser diferente da conta de origem.', field='target_account')
        if not db.execute("SELECT 1 FROM accounts WHERE id=? AND active=1 AND account_type IN ('checking','investment','brokerage')",
                          (target_account,)).fetchone():
            raise FinanceValidationError('Selecione uma conta de destino ativa.', field='target_account')
    if kind in ('subscription', 'transfer', 'conversion'):
        quantity = _number(v.get('quantity'), 'Quantidade', 'quantity', required=kind in ('subscription', 'conversion'))
    if kind == 'conversion':
        ratio_from = quantity
    if kind in ('bonus', 'subscription'):
        unit_cost = _number(v.get('unit_cost'), 'Custo por unidade recebida', 'unit_cost',
                            required=kind == 'subscription', allow_zero=True)
    held = holdings_at(db, day, asset, account=account)
    available = sum((q for q, _ in held.values() if q > 0), Decimal(0))
    if available <= 0:
        raise FinanceValidationError('Não há posição deste ativo na data do evento. Registre antes a posição ou as compras.',
                                     field='asset')
    if quantity is not None and Decimal(quantity) > available:
        raise FinanceValidationError('A quantidade supera a posição na conta e na data do evento.', field='quantity')
    names = dict(db.execute('SELECT id,name FROM investment_assets WHERE id IN (?,?)', (asset, target_asset or asset)))
    detail = [TYPES[kind]]
    if ratio_from:
        detail.append(_ratio_text(ratio_from, ratio_to))
    if target_asset:
        detail.append('recebido: ' + names.get(target_asset, str(target_asset)))
    if quantity:
        detail.append('quantidade ' + quantity.replace('.', ','))
    note = (v.get('description') or '').strip()
    if len(note) > 100:
        raise FinanceValidationError('Evento: informe até 100 caracteres.', field='description')
    if note:
        detail.append(note)
    description = ' · '.join(detail)
    db.execute(f'''INSERT INTO {TABLE}(event_type,account,asset,day,ratio_from,ratio_to,target_asset,target_account,
                   quantity,unit_cost,description) VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
               (kind, account, asset, day, ratio_from, ratio_to, target_asset, target_account, quantity, unit_cost,
                description))
    return {'saved': True, 'event_ref': ['corporate', db.execute('SELECT last_insert_rowid()').fetchone()[0]]}


def remove(db, v):
    event = _id(v.get('event'), 'o evento', 'event')
    if not exists(db) or not db.execute(f'DELETE FROM {TABLE} WHERE id=?', (event,)).rowcount:
        raise FinanceValidationError('O evento não existe mais. Reabra o cadastro.')
    from investment_event_receipts import remove_for
    remove_for(db, 'corporate', event)
    return {'saved': True}


def rows(db):
    if not exists(db):
        return []
    from investment_event_receipts import attached
    files = attached(db, 'corporate')
    return [dict(id=i, account=acc, asset=asset, day=day, description=description, event_type=kind,
                 target_account=target_account, attachment=files.get(i))
            for i, kind, acc, asset, day, description, target_account in db.execute(
                f'SELECT id,event_type,account,asset,day,description,target_account FROM {TABLE} ORDER BY day DESC,id DESC LIMIT 1000')]


def resolve(db, end, account_id=None, asset_id=None, cutoff=None, depth=0, *, include_costs=True):
    """Gera variações de posição (mesmo formato de position_events) para os eventos até end."""
    if depth > MAX_DEPTH:
        return []
    if not exists(db):
        return amortizations(db, end, account_id, asset_id, cutoff)
    query = f'''SELECT id,event_type,account,asset,day,ratio_from,ratio_to,target_asset,target_account,quantity,unit_cost
                FROM {TABLE} WHERE day<=? AND (? IS NULL OR asset=? OR target_asset=?)
                ORDER BY day,id'''
    found = db.execute(query, (end, asset_id, asset_id, asset_id)).fetchall()
    assets = {}

    def describe(asset):
        if asset not in assets:
            assets[asset] = db.execute('SELECT kind,name FROM investment_assets WHERE id=?', (asset,)).fetchone() or ('Outros ativos', str(asset))
        return assets[asset]

    out = []

    def emit(day, account, asset, delta, bought, sold, paid):
        delta, bought, sold = (_clean(Decimal(value)) for value in (delta, bought, sold))
        if (account_id is not None and account != account_id) or (asset_id is not None and asset != asset_id):
            return
        kind, name = describe(asset)
        out.append((day, RANK, account, asset, delta, kind, name, bought, sold, paid))

    for event, kind, account, asset, day, ratio_from, ratio_to, target_asset, target_account, quantity, unit_cost in found:
        if cutoff is not None and (day, event) >= tuple(cutoff):
            continue
        if kind not in ALL_ACCOUNTS and account_id is not None and account_id not in (account, target_account):
            continue
        held = holdings_at(db, day, asset, account=None if kind in ALL_ACCOUNTS else account,
                           cutoff=(day, event), depth=depth, include_costs=include_costs)
        factor = Decimal(ratio_to) / Decimal(ratio_from) if ratio_from and ratio_to else Decimal(1)
        for holder, (units, cost) in sorted(held.items()):
            if units <= 0:
                continue
            whole = describe(asset)[0] in WHOLE_UNIT_CLASSES
            if kind in ('split', 'reverse-split'):
                result = units * factor
                fraction = result - result.to_integral_value(rounding=ROUND_FLOOR) if whole else 0
                if fraction:
                    # Frações de grupamento vão a leilão: saem da posição (em unidades antigas)
                    # com o custo proporcional, antes da conversão.
                    sold = fraction / factor
                    emit(day, holder, asset, -sold, 0, sold, 0)
                    units, result = units - sold, result - fraction
                emit(day, holder, asset, result - units, 0, 0, 0)
            elif kind == 'bonus':
                received = units * factor
                if whole:
                    received = received.to_integral_value(rounding=ROUND_FLOOR)
                paid = received * Decimal(unit_cost) * 100 if unit_cost is not None else 0
                if received:
                    emit(day, holder, asset, received, received, 0, paid)
            elif kind == 'merger':
                emit(day, holder, asset, -units, 0, units, 0)
                emit(day, holder, target_asset, units * factor, units * factor, 0,
                     UNKNOWN_COST if cost is None else Decimal(cost))
            elif kind == 'subscription':
                used = min(units, Decimal(quantity))
                received = Decimal(quantity) * factor
                carried = Decimal(0) if cost is None and used == 0 else (
                    None if cost is None else Decimal(cost) * used / units)
                emit(day, holder, asset, -used, 0, used, 0)
                paid = received * Decimal(unit_cost) * 100
                emit(day, holder, target_asset, received, received, 0,
                     UNKNOWN_COST if carried is None else carried + paid)
            elif kind == 'conversion':
                used = min(units, Decimal(quantity))
                received = Decimal(ratio_to) * used / Decimal(quantity)
                carried = None if cost is None else Decimal(cost) * used / units
                emit(day, holder, asset, -used, 0, used, 0)
                emit(day, holder, target_asset, received, received, 0, UNKNOWN_COST if carried is None else carried)
            elif kind == 'transfer':
                moved = units if quantity is None else min(units, Decimal(quantity))
                carried = None if cost is None else Decimal(cost) * moved / units
                emit(day, holder, asset, -moved, 0, moved, 0)
                emit(day, target_account, asset, moved, moved, 0, UNKNOWN_COST if carried is None else carried)
    out.extend(amortizations(db, end, account_id, asset_id, cutoff))
    return out


def amortizations(db, end, account_id=None, asset_id=None, cutoff=None):
    """Amortização de cotas devolve capital: reduz o custo da posição na conta do crédito."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='investment_payouts'").fetchone():
        return []
    reversed_filter = ('AND p.entry_id NOT IN (SELECT entry_id FROM investment_operation_reversals)'
                       if db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_operation_reversals'").fetchone()
                       else '')
    limit = end if cutoff is None else min(end, cutoff[0])
    rows = db.execute(f'''SELECT p.day,p.cash_account,p.asset,p.cents,a.kind,a.name
        FROM investment_payouts p JOIN investment_assets a ON a.id=p.asset
        JOIN lifecycle_entries e ON e.id=p.entry_id
        WHERE p.payout_type IN ('amortization','restitution') AND e.deleted=0 AND p.day<=?
          AND (? IS NULL OR p.cash_account=?) AND (? IS NULL OR p.asset=?) {reversed_filter}''',
        (limit, account_id, account_id, asset_id, asset_id))
    return [(day, RANK, account, asset, Decimal(0), kind, name, Decimal(0), Decimal(0), -Decimal(cents))
            for day, account, asset, cents, kind, name in rows]
