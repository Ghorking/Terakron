"""Edição da nota de corretagem importada (08/12/2026).

A nota abre no mesmo formato da conferência da importação. Valem os valores impressos (líquido, custos e IRRF);
podem ser corrigidos a data de liquidação, o lançamento do IRRF na conta e a distribuição dos outros custos.
A confirmação atualiza nota, carteira e Extrato juntos, na mesma transação.
"""
import json
import re
from hashlib import sha256

from account_dates import today_in_sao_paulo
from finance_validation import FinanceValidationError
from investment_settlement import table_exists

IRRF_TABLES = ('investment_note_irrf_entries', 'investment_note_external_irrf')


def note_number(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{1,19}', value) or not 0 < int(value) < 2**63:
        raise FinanceValidationError('Nota não encontrada.')
    return int(value)


def linked(db, table, note_id):
    if not table_exists(db, table):
        return None
    row = db.execute(f'''SELECT e.id,e.account_id,e.kind,e.cents,e.deleted,e.state,e.revision,
            e.realized_day,e.expected_day,e.movement_id
        FROM {table} l JOIN lifecycle_entries e ON e.id=l.entry_id WHERE l.note_id=?''', (note_id,)).fetchone()
    if not row:
        return None
    keys = ('id', 'account_id', 'kind', 'cents', 'deleted', 'state', 'revision', 'realized_day', 'expected_day', 'movement_id')
    entry = dict(zip(keys, row))
    entry['table'] = table
    entry['day'] = entry['realized_day'] or entry['expected_day']
    return entry


def evidence(db, note_id):
    if not table_exists(db, 'investment_note_review'):
        return None
    row = db.execute('SELECT evidence FROM investment_note_review WHERE note_id=?', (note_id,)).fetchone()
    return json.loads(row[0]) if row else None


def groups(trades):
    grouped = {}
    for index, trade in enumerate(trades):
        symbol = (trade.get('instrument') or {}).get('ticker') or trade.get('security')
        grouped.setdefault((symbol, trade.get('option_month'), trade.get('side')), []).append(index)
    return list(grouped.values())


def reallocated(trades, other, method):
    """Redistribui os outros custos (o total impresso não muda), como na conferência da importação."""
    from note_conference import allocate
    trades = [dict(trade) for trade in trades]
    sets = groups(trades)
    weights = [sum(trades[i]['gross_cents'] for i in ids) for ids in sets]
    for ids, share in zip(sets, allocate(other, weights if method == 'value' else [1] * len(sets))):
        for i, cents in zip(ids, allocate(share, [trades[i]['gross_cents'] for i in ids])):
            trades[i]['other_cents'] = cents
            trades[i]['fee_cents'] = trades[i].get('b3_cents', 0) + cents
    return trades


def state(db, note_id):
    from investment_note_actions import correction
    from investment_notes import note_history
    note = note_history(db, note_id=note_id)
    if not note or correction(db, note_id):
        raise FinanceValidationError('A nota não está disponível para edição.')
    proof = evidence(db, note_id) or {}
    review = proof.get('review') or {}
    settlement = linked(db, 'investment_note_settlements', note_id)
    irrf = next((entry for entry in (linked(db, table, note_id) for table in IRRF_TABLES) if entry), None)
    return note, proof, review, settlement, irrf


def revision_of(db, note_id, note, proof, settlement, irrf):
    trades = db.execute('SELECT trades_json FROM investment_notes WHERE id=?', (note_id,)).fetchone()[0]
    marks = [note['edit_revision'], trades, proof,
             [(e['id'], e['revision'], e['deleted']) for e in (settlement, irrf) if e]]
    return sha256(json.dumps(marks, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def preview(db, note_id):
    from investment_notes import eligible_accounts
    note, proof, review, settlement, irrf = state(db, note_id)
    trades = note['trades']
    gross = sum(t['gross_cents'] if t.get('side') == 'V' else -t['gross_cents'] for t in trades)
    deduct = review.get('deduct')
    calculated = gross - note['fees_cents'] - (note['withholding_cents'] if deduct else 0)
    futures = proof.get('market') == 'futuros' or any(t.get('futures_cents_per_point') for t in trades)
    other = review.get('other')
    can_rate = (not futures and type(other) is int and other > 0 and len(groups(trades)) > 1
                and 'trade_groups' not in note)
    active_irrf = bool(irrf and not irrf['deleted'])
    result = dict(
        note=str(note_id), number=note['number'], broker=note['broker'], account=note['account'],
        account_id=note['account_id'], accounts=eligible_accounts(db), editable=True, can_deduct=bool(proof),
        trading_day=note['trading_day'], settlement_day=note['settlement_day'],
        gross_cents=gross, fees_cents=note['fees_cents'], b3_cents=review.get('b3'), other_cents=other,
        fees=review.get('fees') or {}, withholding_cents=note['withholding_cents'], net_cents=note['net_cents'],
        calculated_net_cents=calculated, difference_cents=note['net_cents'] - calculated,
        deduct=deduct, method=review.get('method', 'orders'), can_rate=can_rate,
        post_irrf=active_irrf, can_post_irrf=bool(note['withholding_cents'] and deduct is not True and settlement),
        irrf_external=bool(irrf and irrf['table'] == 'investment_note_external_irrf'),
        trades=trades, settlement_entry=settlement and {k: settlement[k] for k in ('id', 'state', 'day', 'deleted')},
        irrf_entry=irrf and {k: irrf[k] for k in ('id', 'state', 'day', 'deleted', 'cents')},
        divergence=note.get('divergence'))
    result['revision'] = revision_of(db, note_id, note, proof, settlement, irrf)
    return result


def amount_text(cents):
    return f'{cents // 100}.{cents % 100:02d}'


DAY = re.compile(r'\d{4}-\d{2}-\d{2}')
PRICE = re.compile(r'\d{1,12}(\.\d{1,8})?')
CENTS_MAX = 99_999_999_999


def cents_value(value, label, *, signed=False):
    if type(value) is not int or not (-CENTS_MAX if signed else 0) <= value <= CENTS_MAX:
        raise FinanceValidationError(f'Confira {label}.')
    return value


def edited_values(db, note, values, items):
    """08/12/2026 (r22): valores digitados pelo titular no pop-up. Devolve a nota e as operações corrigidas."""
    from investment_notes import eligible_account
    from investment_valuation import registered_securities
    if not isinstance(values, dict) or not isinstance(items, list):
        raise FinanceValidationError('Confira os valores da nota.')
    header = dict(trading_day=note['trading_day'], net_cents=note['net_cents'],
                  withholding_cents=note['withholding_cents'], account_id=note['account_id'], deduct=None)
    unknown = set(values) - set(header)
    if unknown:
        raise FinanceValidationError('Confira os valores da nota.')
    header.update(values)
    if not isinstance(header['trading_day'], str) or not DAY.fullmatch(header['trading_day']):
        raise FinanceValidationError('Informe a data do pregão.', field='trading_day')
    cents_value(header['net_cents'], 'o líquido da nota', signed=True)
    cents_value(header['withholding_cents'], 'o IRRF da nota')
    if type(header['account_id']) is not int:
        raise FinanceValidationError('Selecione a conta da nota.', field='account_id')
    if header['account_id'] != note['account_id']:
        eligible_account(db, header['account_id'])
    if header['deduct'] is not None and type(header['deduct']) is not bool:
        raise FinanceValidationError('Confira a escolha Descontar IRRF do líquido.')
    trades = [dict(trade) for trade in note['trades']]
    if items and len(items) != len(trades):
        raise FinanceValidationError('A quantidade de operações mudou. Reabra a edição da nota.', code='203')
    identifiers = None
    for trade, item in zip(trades, items):
        if not isinstance(item, dict) or set(item) - {'ticker', 'quantity', 'unit_price', 'gross_cents', 'b3_cents',
                                                      'other_cents', 'fee_cents'}:
            raise FinanceValidationError('Confira os valores das operações.')
        quantity = item.get('quantity', trade['quantity'])
        if type(quantity) is not int or not 0 < quantity < 10**12:
            raise FinanceValidationError('Informe a quantidade de cada operação.', field='quantity')
        if quantity != trade['quantity'] and trade.get('day_trade_quantity'):
            raise FinanceValidationError('A quantidade de uma operação de day trade não pode ser editada aqui. '
                                         'Exclua a nota e importe de novo.')
        price = item.get('unit_price', trade.get('unit_price'))
        if price is not None and (not isinstance(price, str) or not PRICE.fullmatch(price)):
            raise FinanceValidationError('Informe o preço de cada operação.', field='unit_price')
        trade['quantity'] = quantity
        if price is not None:
            trade['unit_price'] = price
        trade['gross_cents'] = cents_value(item.get('gross_cents', trade['gross_cents']), 'o valor bruto da operação')
        if 'b3_cents' in trade or 'other_cents' in trade or 'b3_cents' in item or 'other_cents' in item:
            trade['b3_cents'] = cents_value(item.get('b3_cents', trade.get('b3_cents', 0)), 'as taxas B3')
            trade['other_cents'] = cents_value(item.get('other_cents', trade.get('other_cents', 0)), 'os outros custos')
            trade['fee_cents'] = trade['b3_cents'] + trade['other_cents']
        else:
            trade['fee_cents'] = cents_value(item.get('fee_cents', trade.get('fee_cents', 0)), 'os custos da operação')
        ticker = item.get('ticker')
        current = (trade.get('instrument') or {}).get('ticker')
        if isinstance(ticker, str):
            ticker = ticker.strip().upper()
        if ticker is not None and ticker != current:
            if not isinstance(ticker, str) or not re.fullmatch(r'[A-Z0-9]{4,12}', ticker.strip().upper()):
                raise FinanceValidationError('Informe o ticker da operação.', field='ticker')
            ticker = ticker.strip().upper()
            identifiers = identifiers if identifiers is not None else registered_securities(db)
            matches = identifiers.get(ticker.casefold(), set())
            if len(matches) != 1:
                raise FinanceValidationError(f'O ticker {ticker} não está cadastrado na carteira. Cadastre o ativo '
                                             'ou use Buscar ticker antes de trocar.', field='ticker')
            asset, _kind, name = next(iter(matches))
            trade['asset_id'] = asset
            trade['instrument'] = dict(trade.get('instrument') or {}, ticker=ticker)
            trade['security'] = name
    return header, trades


def apply(db, accounts, data, check_balance):
    from beta_writes import BetaWrites
    from investment_operation_changes import update_cash
    note_id = note_number(data.get('note'))
    note, proof, review, settlement, irrf = state(db, note_id)
    if data.get('revision') != revision_of(db, note_id, note, proof, settlement, irrf):
        raise FinanceValidationError('A nota ou o Extrato mudou. Reabra a edição da nota.', code='203')
    current = preview(db, note_id)
    try:
        values = json.loads(data.get('values') or '{}')
    except ValueError:
        raise FinanceValidationError('Confira os valores da nota.') from None
    header, trades = edited_values(db, note, values, data.get('items') or [])
    day = data.get('settlement_day')
    if not isinstance(day, str) or not DAY.fullmatch(day) or day < header['trading_day']:
        raise FinanceValidationError('Informe a liquidação a partir da data do pregão.', field='settlement_day')
    post = data.get('post_irrf')
    method = data.get('method')
    if type(post) is not bool or method not in ('orders', 'value'):
        raise FinanceValidationError('Confira as escolhas da nota.')
    if not proof and header['deduct'] is not None and header['deduct'] != current['deduct']:
        raise FinanceValidationError('Nesta nota o IRRF não é descontado do líquido; use Criar lançamento do IRRF na conta?.')
    deduct = header['deduct'] if header['deduct'] is not None else current['deduct']
    tax = header['withholding_cents']
    want_irrf = bool(post and tax and deduct is not True)
    if post and not want_irrf and not current['post_irrf']:
        raise FinanceValidationError('Esta nota não tem IRRF a lançar na conta. Informe o IRRF e marque Não em '
                                     'Descontar IRRF do líquido?.', field='post_irrf')
    if want_irrf and not settlement:
        raise FinanceValidationError('Esta nota não tem lançamento de liquidação para receber o IRRF.')
    if method != current['method'] and not current['can_rate']:
        raise FinanceValidationError('A distribuição dos custos desta nota não pode ser alterada.')
    today = today_in_sao_paulo().isoformat()
    key = data['request_key']
    reason = 'Edição da nota ' + note['number']
    changes = {}
    trades_changed = trades != note['trades']
    if trades_changed or method != current['method']:
        from investment_manual_daytrade import require_unlinked
        require_unlinked(db, note_id)
    if method != current['method']:
        other = sum(t.get('other_cents', 0) for t in trades)
        trades = reallocated(trades, other, method)
        changes['method'] = [current['method'], method]
    if trades != note['trades']:
        changes['trades'] = [[{k: t.get(k) for k in ('security', 'quantity', 'unit_price', 'gross_cents', 'fee_cents')}
                              for t in rows] for rows in (note['trades'], trades)]
    fees = sum(t.get('fee_cents', 0) for t in trades)
    account = header['account_id']
    net = header['net_cents']
    for name, old, new in (('trading_day', note['trading_day'], header['trading_day']),
                           ('account_id', note['account_id'], account), ('net_cents', note['net_cents'], net),
                           ('withholding_cents', note['withholding_cents'], tax), ('fees_cents', note['fees_cents'], fees),
                           ('settlement_day', note['settlement_day'], day), ('deduct', current['deduct'], deduct)):
        if old != new:
            changes[name] = [old, new]
    # Lançamentos vinculados: liquidação (líquido, data e conta) e IRRF (valor, data e conta).
    touched = {e['account_id'] for e in (settlement, irrf) if e} | ({account} if settlement or want_irrf else set())
    before = BetaWrites._balances(db, tuple(touched)) if touched else None
    settlement_account = account if settlement and settlement['account_id'] == note['account_id'] else (
        settlement['account_id'] if settlement else account)
    if settlement and not settlement['deleted']:
        full = accounts.entry_lifecycle._get(db, settlement['id'])
        signed = full['cents'] if full['kind'] == 'income' else -full['cents']
        if net and (net > 0) != (signed > 0) and signed:
            raise FinanceValidationError('O líquido mudou de sinal (crédito/débito). Exclua a nota e importe de novo.',
                                         field='net_cents')
        if (abs(net), day, settlement_account) != (full['cents'], settlement['day'], full['account_id']):
            if settlement['state'] == 3:
                raise FinanceValidationError('A liquidação da nota está conciliada. Desfaça a conciliação no Extrato antes.')
            if not net:
                raise FinanceValidationError('Informe o líquido da nota.', field='net_cents')
            update_cash(accounts, dict(full, account_id=settlement_account), {'settlement': day, 'cents': abs(net)},
                        key + '-' + str(settlement['id']), reason, today)
    active_irrf = bool(irrf and not irrf['deleted'])
    if active_irrf and not want_irrf:
        if irrf['state'] == 3:
            raise FinanceValidationError('O lançamento do IRRF está conciliado. Desfaça a conciliação no Extrato antes.')
        BetaWrites._set_deleted_entry(db, accounts, dict(entry_id=irrf['id'], expected_revision=irrf['revision'],
                                      deleted=True, reason=reason), check_balance, track_balance=False)
        db.execute(f'DELETE FROM {irrf["table"]} WHERE note_id=?', (note_id,))
    elif active_irrf:
        full = accounts.entry_lifecycle._get(db, irrf['id'])
        target_account = settlement_account if irrf['table'] == 'investment_note_irrf_entries' else full['account_id']
        if (tax, day, target_account) != (full['cents'], irrf['day'], full['account_id']):
            if irrf['state'] == 3:
                raise FinanceValidationError('O lançamento do IRRF está conciliado. Desfaça a conciliação no Extrato antes.')
            update_cash(accounts, dict(full, account_id=target_account), {'settlement': day, 'cents': tax},
                        key + '-' + str(irrf['id']), reason, today)
    elif want_irrf:
        debit = dict(account_id=settlement_account, kind='expense',
                     description='IRRF ' + note['broker'] + ' · Nota ' + note['number'], amount=amount_text(tax))
        if day > today:
            entry_id = accounts.entry_lifecycle.save(dict(debit, state=1, expected_day=day,
                                                          request_key='invest-note-irrf-edit-' + key))['id']
        else:
            entry_id = accounts.entry_lifecycle.adopt(movement_id=accounts.add_movement(dict(debit, day=day)))['id']
        for table in IRRF_TABLES:
            if table_exists(db, table):
                db.execute(f'DELETE FROM {table} WHERE note_id=?', (note_id,))
        db.execute('''CREATE TABLE IF NOT EXISTS investment_note_irrf_entries(
            note_id INTEGER PRIMARY KEY REFERENCES investment_notes(id),
            entry_id INTEGER NOT NULL UNIQUE REFERENCES lifecycle_entries(id))''')
        db.execute('INSERT INTO investment_note_irrf_entries VALUES(?,?)', (note_id, entry_id))
    if active_irrf != want_irrf:
        changes['post_irrf'] = [active_irrf, want_irrf]
    if not changes:
        raise FinanceValidationError('Nenhuma alteração na nota.')
    import sqlite3
    try:
        db.execute('''UPDATE investment_notes SET trading_day=?,settlement_day=?,account_id=?,net_cents=?,
            withholding_cents=?,fees_cents=?,trades_json=? WHERE id=?''',
                   (header['trading_day'], day, account, net, tax, fees,
                    json.dumps(trades, ensure_ascii=False, separators=(',', ':')), note_id))
    except sqlite3.IntegrityError:
        raise FinanceValidationError('Já existe outra nota com esse número, corretora, conta e pregão.', code='203') from None
    if settlement and account != note['account_id'] and table_exists(db, 'investment_note_settlements'):
        columns = {row[1] for row in db.execute('PRAGMA table_info(investment_note_settlements)')}
        if 'account_id' in columns:
            db.execute('UPDATE investment_note_settlements SET account_id=? WHERE note_id=?', (settlement_account, note_id))
    # Diferença entre o calculado e o líquido informado (vale o que o titular informou; a diferença fica registrada).
    gross = sum(t['gross_cents'] if t.get('side') == 'V' else -t['gross_cents'] for t in trades)
    calculated = gross - fees - (tax if deduct else 0)
    from investment_notes import record_divergence
    if net != calculated:
        record_divergence(db, note_id, dict(reported_net_cents=net, difference_cents=net - calculated),
                          accounts._context.audit_actor)
    elif table_exists(db, 'investment_note_divergences'):
        db.execute('DELETE FROM investment_note_divergences WHERE note_id=?', (note_id,))
    if proof:
        updated = dict(proof)
        b3 = sum(t.get('b3_cents', 0) for t in trades)
        other = sum(t.get('other_cents', 0) for t in trades)
        updated['review'] = dict(review, post_irrf=want_irrf, method=method, deduct=deduct,
                                 **({'b3': b3, 'other': other} if any('b3_cents' in t for t in trades) else {}),
                                 choices=dict(review.get('choices') or {}, post_irrf=want_irrf, method=method, deduct=deduct))
        db.execute('UPDATE investment_note_review SET evidence=? WHERE note_id=?',
                   (json.dumps(updated, ensure_ascii=False), note_id))
    if before is not None:
        check_balance(before, BetaWrites._balances(db, tuple(touched)))
    db.execute('''CREATE TABLE IF NOT EXISTS investment_note_edits(id INTEGER PRIMARY KEY,
        note_id INTEGER NOT NULL REFERENCES investment_notes(id), day TEXT NOT NULL, changes TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT(strftime('%Y-%m-%dT%H:%M:%fZ','now')))''')
    db.execute('INSERT INTO investment_note_edits(note_id,day,changes) VALUES(?,?,?)',
               (note_id, today, json.dumps(changes, ensure_ascii=False)))
    return dict(id=note_id, changes=changes)

