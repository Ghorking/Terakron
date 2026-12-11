"""Editar condições de um título de renda fixa já cadastrado (indexador, taxa, vencimento, emissor).

A alteração não movimenta o caixa: corrige o cadastro do título, o nome do ativo e guarda o histórico.
Sem confirm='1' devolve só a prévia (antes/depois e valor estimado), desfazendo tudo."""
import json
from datetime import date

from finance_validation import FinanceValidationError
from investment_settlement import table_exists

FIELDS = {'asset', 'expiry', 'issuer', 'cnpj', 'rate_type', 'rate', 'code', 'title', 'confirm'}


def _estimate(db, asset, today):
    from investment_valuation import valuation_points
    point, = valuation_points(db, [today], asset_id=asset, include_holdings=True, market_quotes=True)
    values = [row['cents'] for row in point['holdings'] if row['asset'] == asset]
    return None if not values or any(value is None for value in values) else sum(values)


def _first_application(db, asset):
    for table, column in (('investment_fund_applications', 'settlement_day'), ('investment_positions', 'day')):
        if table_exists(db, table):
            try:
                row = db.execute(f'SELECT MIN({column}) FROM {table} WHERE asset=?', (asset,)).fetchone()
            except Exception:
                continue
            if row and row[0]:
                return row[0]
    return '1900-01-01'


def edit(db, values, today=None, *, product=None):
    from fixed_income_application import read_terms
    today = today or date.today().isoformat()
    try:
        asset = int(values['asset'])
    except (TypeError, ValueError):
        raise FinanceValidationError('Selecione um título válido.', field='asset')
    if not table_exists(db, 'investment_fixed_titles'):
        raise FinanceValidationError('Este ativo não tem condições de título cadastradas.')
    row = db.execute('''SELECT t.terms,t.instrument_key,a.name,a.kind,a.active,a.revision FROM investment_fixed_titles t
                        JOIN investment_assets a ON a.id=t.asset WHERE t.asset=?''', (asset,)).fetchone()
    if not row:
        raise FinanceValidationError('Este ativo não tem condições de título cadastradas.')
    old_terms, old_key, old_name, kind, active, revision = row
    stored_terms = old_terms
    old_terms = json.loads(stored_terms)
    if not active:
        raise FinanceValidationError('Reative o ativo antes de editar as condições.')
    treasury = 'title' in old_terms
    if product is not None:
        kind = product
    fields = {'expiry': values.get('expiry', '')}
    if treasury:
        fields.update(kind='treasury', title=values.get('title', ''), quantity='1')
    else:
        fields.update(kind='private' if kind != 'CDB' else 'cdb', issuer=values.get('issuer', ''), cnpj=values.get('cnpj', ''),
                      rate_type=values.get('rate_type', ''), rate=values.get('rate', ''), code=values.get('code', ''))
        if kind != 'CDB':
            fields['product'] = kind
    instrument = read_terms({'fixed_terms': fields, 'settlement_day': _first_application(db, asset)})
    new_key = json.dumps(instrument['key'], ensure_ascii=False, separators=(',', ':'))
    if db.execute('SELECT 1 FROM investment_fixed_titles WHERE instrument_key=? AND asset<>?', (new_key, asset)).fetchone():
        raise FinanceValidationError('Já existe outro título com essas condições. Confira os dados.')
    from investment_records import asset_class_label
    if 'asset_class' in old_terms:
        old_terms = dict(old_terms, asset_class=asset_class_label(old_terms['asset_class']))
    new_terms = {k: v for k, v in instrument.items() if k not in ('key', 'quantity', 'name')}
    name = instrument['name']
    if db.execute('SELECT 1 FROM investment_assets WHERE name=? AND id<>?', (name, asset)).fetchone():
        name += ' · ' + (instrument.get('cnpj') or str(asset))
    changed = new_terms != {k: v for k, v in old_terms.items() if k in new_terms} or set(new_terms) != set(old_terms)
    if not changed:
        raise FinanceValidationError('As condições informadas são iguais às cadastradas.')
    before = _estimate(db, asset, today)
    db.execute('SAVEPOINT title_terms')
    try:
        db.execute('UPDATE investment_fixed_titles SET instrument_key=?,terms=? WHERE asset=?',
                   (new_key, json.dumps(new_terms, ensure_ascii=False), asset))
        db.execute('UPDATE investment_assets SET name=?,kind=?,revision=revision+1 WHERE id=?', (name, instrument['asset_class'], asset))
        after = _estimate(db, asset, today)
        if values.get('confirm') == '1':
            db.execute('''CREATE TABLE IF NOT EXISTS investment_fixed_title_changes(
                          id INTEGER PRIMARY KEY, asset INTEGER NOT NULL REFERENCES investment_assets(id),
                          changed_on TEXT NOT NULL, before_terms TEXT NOT NULL, after_terms TEXT NOT NULL,
                          before_name TEXT NOT NULL, after_name TEXT NOT NULL)''')
            db.execute('INSERT INTO investment_fixed_title_changes(asset,changed_on,before_terms,after_terms,before_name,after_name) '
                       'VALUES(?,?,?,?,?,?)', (asset, today, stored_terms,
                                               json.dumps(new_terms, ensure_ascii=False), old_name, name))
            db.execute('RELEASE title_terms')
        else:
            db.execute('ROLLBACK TO title_terms')
            db.execute('RELEASE title_terms')
    except Exception:
        db.execute('ROLLBACK TO title_terms')
        db.execute('RELEASE title_terms')
        raise
    return dict(asset_id=asset, confirmed=values.get('confirm') == '1', before=dict(name=old_name, terms=old_terms, cents=before),
                after=dict(name=name, terms=new_terms, cents=after))


def history(db, asset):
    if not table_exists(db, 'investment_fixed_title_changes'):
        return []
    return [dict(changed_on=d, before_name=b, after_name=a) for d, b, a in db.execute(
        'SELECT changed_on,before_name,after_name FROM investment_fixed_title_changes WHERE asset=? ORDER BY id DESC', (asset,))]
