"""Edit a private title and its manually valued opening position together."""
import json
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from finance_validation import FinanceValidationError
from investment_records import PRIVATE_TITLES, asset_class_label, decimal, save
from investment_settlement import table_exists

SOURCE = 'Posição informada pelo usuário'
PRODUCTS = {'CDB', *PRIVATE_TITLES}


def _account_id(value):
    if not re.fullmatch(r'[1-9][0-9]{0,18}', str(value)) or int(value) > 2**63-1:
        raise FinanceValidationError('Selecione uma conta ou título válido.')
    return int(value)


def _day(value):
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise FinanceValidationError('Informe uma data válida.', field='day')


def _cost(db, account, asset, day):
    if not table_exists(db, 'investment_position_costs'):
        return ''
    row = db.execute('SELECT average_price FROM investment_position_costs WHERE account=? AND asset=? AND day=?',
                     (account, asset, day)).fetchone()
    return row[0] if row else ''


def _snapshot(revision, value, applied, quantity):
    return dict(revision=revision, value=value, applied=applied, quantity=quantity)


def _linked_application(db, account, asset, day):
    return table_exists(db, 'investment_fund_applications') and db.execute(
        'SELECT 1 FROM investment_fund_applications WHERE account=? AND asset=? AND day=?',
        (account,asset,day)).fetchone() is not None


def _unit(total, quantity, field):
    if Decimal(total).as_tuple().exponent < -2:
        raise FinanceValidationError('Informe o total em reais com até duas casas decimais.',field=field)
    exact = Decimal(total) / Decimal(quantity)
    unit = exact.quantize(Decimal('0.000000000001'),rounding=ROUND_HALF_UP)
    if (unit * Decimal(quantity)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) != Decimal(total):
        raise FinanceValidationError('A quantidade e o total excedem a precisão suportada.',field=field)
    return decimal(format(unit.normalize(),'f'),'Valor por unidade',field='price')


def attach_values(db, result):
    assets = {a['id']: a for a in result['assets'] if a['active'] and a['kind'] in PRODUCTS}
    # 1.0089 r22 (P_EDITAR_PRECO_MEDIO_01): o preço médio gravado da posição inicial volta ao abrir Editar ativo.
    if table_exists(db, 'investment_position_costs'):
        costs = {(a, s, d): p for a, s, d, p in db.execute('SELECT account, asset, day, average_price FROM investment_position_costs')}
        for row in result['positions']:
            price = costs.get((row['account'], row['asset'], row['day']))
            if price not in (None, ''):
                row['average_price'] = price
    quotes = {(q['asset'], q['day']):q['price'] for q in result['quotes'] if q['source'] == SOURCE}
    for row in result['positions']:
        asset = assets.get(row['asset'])
        value = quotes.get((row['asset'],row['day']))
        if asset and Decimal(row['quantity']) > 0 and value is not None and not _linked_application(
                db,row['account'],row['asset'],row['day']):
            row['initial_value'] = _snapshot(asset['revision'], value,
                                             _cost(db,row['account'],row['asset'],row['day']),row['quantity'])


def edit(db, values):
    from fixed_income_terms_edit import edit as edit_terms

    asset = _account_id(values['asset'])
    account = _account_id(values['account'])
    original_account = _account_id(values['original_account'])
    old_day, new_day = _day(values['original_day']), _day(values['day'])
    origin = (original_account,asset,old_day)
    changed_key = (account,new_day) != (original_account,old_day)
    product = asset_class_label(values['product']) if isinstance(values['product'], str) else ''
    if product not in PRODUCTS or values['confirm'] not in ('0','1'):
        raise FinanceValidationError('Confira o tipo do título e a confirmação.')
    value = decimal(values['value'],'Valor na data',field='price')
    if Decimal(value) <= 0:
        raise FinanceValidationError('Informe um valor positivo para a posição.',field='value')
    quantity = decimal(values['quantity'],'Quantidade',field='quantity')
    if Decimal(quantity) <= 0:
        raise FinanceValidationError('Informe uma quantidade positiva.',field='quantity')
    value = _unit(value,quantity,'value')
    applied = values['applied']
    if applied != '':
        applied = decimal(applied,'Valor aplicado',field='price')
        if Decimal(applied) < 0:
            raise FinanceValidationError('Informe um valor aplicado válido.',field='applied')
        applied = _unit(applied,quantity,'applied')
    db.execute('SAVEPOINT opening_position_edit')
    try:
        title = db.execute('''SELECT a.kind,a.revision,t.terms
            FROM investment_assets a JOIN investment_fixed_titles t ON t.asset=a.id
            WHERE a.id=? AND a.active=1''',(asset,)).fetchone() if table_exists(db,'investment_fixed_titles') else None
        position = db.execute('SELECT quantity FROM investment_positions WHERE account=? AND asset=? AND day=?',origin).fetchone()
        quote = db.execute('SELECT price,source FROM investment_quotes WHERE asset=? AND day=?',(asset,old_day)).fetchone()
        if (not title or asset_class_label(title[0]) not in PRODUCTS or not position or Decimal(position[0])<=0
                or not quote or quote[1]!=SOURCE or _linked_application(db,*origin)):
            raise FinanceValidationError('Esta posição inicial por valor não foi encontrada. Reabra a Carteira.')
        before = _snapshot(title[1],quote[0],_cost(db,*origin),position[0])
        if values['expected'] != before:
            raise FinanceValidationError('A posição ou o título mudou. Reabra o formulário.')
        if not db.execute("""SELECT 1 FROM accounts WHERE id=? AND active=1
            AND account_type IN ('checking','investment','brokerage')""",(account,)).fetchone():
            raise FinanceValidationError('Selecione uma conta de investimento ativa.',field='account')
        if changed_key and db.execute('SELECT 1 FROM investment_positions WHERE account=? AND asset=? AND day=?',
                                     (account,asset,new_day)).fetchone():
            raise FinanceValidationError('Já existe posição deste título na conta e data informadas.',field='day')
        other = db.execute('SELECT 1 FROM investment_positions WHERE asset=? AND day=? AND account<>?',
                           (asset,old_day,original_account)).fetchone()
        value_changed = Decimal(value) != Decimal(quote[0])
        if new_day == old_day and other and value_changed:
            raise FinanceValidationError('O valor nesta data é usado por outra posição. Confira a data.',field='value')
        if new_day != old_day and db.execute('SELECT 1 FROM investment_quotes WHERE asset=? AND day=?',(asset,new_day)).fetchone():
            raise FinanceValidationError('Já existe uma cotação para o título na nova data.',field='day')
        expiry = _day(values['expiry'])
        latest_position = db.execute('SELECT MAX(day) FROM investment_positions WHERE asset=? AND NOT (account=? AND day=?)',
                                     (asset,original_account,old_day)).fetchone()[0]
        if expiry < max(new_day,latest_position or new_day):
            raise FinanceValidationError('O vencimento não pode ser anterior à posição.',field='expiry')
        if table_exists(db,'investment_fund_applications'):
            latest_app = db.execute('SELECT MAX(settlement_day) FROM investment_fund_applications WHERE asset=?',(asset,)).fetchone()[0]
            if latest_app and (expiry < latest_app or product != asset_class_label(title[0])):
                raise FinanceValidationError('Confira o tipo e o vencimento em relação às aplicações do título.',field='expiry')
        old_terms = json.loads(title[2])
        keys = ('issuer','cnpj','rate_type','rate','expiry','code')
        terms = {key:values[key] for key in keys}
        terms_changed = product != asset_class_label(title[0]) or any(terms[k] != old_terms.get(k,'') for k in keys)
        if changed_key or applied != before['applied'] or Decimal(quantity) != Decimal(position[0]):
            if table_exists(db,'investment_position_costs'):
                db.execute('DELETE FROM investment_position_costs WHERE account=? AND asset=? AND day=?',origin)
            db.execute('DELETE FROM investment_positions WHERE account=? AND asset=? AND day=?',origin)
            save(db,'position-add',dict(account=account,asset=asset,day=new_day,quantity=quantity,average_price=applied))
        if new_day != old_day:
            if not other:
                db.execute('DELETE FROM investment_quotes WHERE asset=? AND day=?',(asset,old_day))
            save(db,'quote-add',dict(asset=asset,day=new_day,price=value,source=SOURCE))
        elif value_changed:
            db.execute('UPDATE investment_quotes SET price=? WHERE asset=? AND day=?',(value,asset,old_day))
        if terms_changed:
            edit_terms(db,dict(terms,asset=asset,confirm='1'),product=product)
        if values['confirm']=='0':
            db.execute('ROLLBACK TO opening_position_edit')
        db.execute('RELEASE opening_position_edit')
    except Exception:
        db.execute('ROLLBACK TO opening_position_edit')
        db.execute('RELEASE opening_position_edit')
        raise
    return {'saved':values['confirm']=='1','asset_id':asset}
