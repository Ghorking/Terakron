"""Validate the receipt terms and identify a fixed income instrument."""

import json
from decimal import Decimal

from finance_validation import FinanceValidationError
from fund_registration import application_day
from investment_records import PRIVATE_TITLES, asset_class_label, canonical_cnpj, decimal, save, text
from investment_settlement import table_exists
from note_market import folded


RATES = {
    'cdi': '% do CDI',
    'fixed': '% a.a. prefixado',
    'ipca': '% a.a. + IPCA',
    'cdi-plus': '% a.a. + CDI',
    'selic': '% da Selic',
    'igpm': '% a.a. + IGP-M',
    'tr': '% a.a. + TR',
}


def read_terms(data):
    terms = data.get('fixed_terms')
    if type(terms) is not dict or data.get('fund_proof'):
        raise FinanceValidationError('Confira os dados do título.')
    family = terms.get('kind')
    common = {'kind', 'expiry'}
    treasury_fields = common | {'title', 'quantity'}
    cdb_fields = common | {'issuer', 'cnpj', 'rate_type', 'rate', 'code'}
    if not ((family == 'treasury' and terms.keys() == treasury_fields) or
            (family == 'cdb' and terms.keys() == cdb_fields) or
            (family == 'private' and terms.keys() == cdb_fields | {'product'} and asset_class_label(terms.get('product')) in PRIVATE_TITLES)):
        raise FinanceValidationError('Confira os dados do título.')
    if not terms['expiry']:
        raise FinanceValidationError('Informe o vencimento do título.', field='fixed_expiry')
    expiry = application_day(terms['expiry'], 'fixed_expiry')
    if expiry < application_day(data['settlement_day'], 'settlement_day'):
        raise FinanceValidationError('O vencimento deve ser igual ou posterior à liquidação.', field='fixed_expiry')
    formatted_expiry = expiry.strftime('%d/%m/%Y')
    if family == 'treasury':
        title = ' '.join(text(terms['title'], 'Título', 80).split())
        normalized_title = folded(title)
        if not normalized_title:
            raise FinanceValidationError('Informe o nome do título do Tesouro.', field='fixed_title')
        quantity = decimal(terms['quantity'], 'Quantidade de títulos', field='quantity')
        if Decimal(quantity) <= 0:
            raise FinanceValidationError('Informe uma quantidade de títulos positiva.', field='quantity')
        return dict(name=f'{title} · {formatted_expiry}', asset_class='Tesouro Direto',
                    key=('treasury', normalized_title, expiry.isoformat()), quantity=quantity,
                    expiry=expiry.isoformat(), title=title)

    issuer = ' '.join(text(terms['issuer'], 'Emissor', 80).split())
    raw_cnpj, rate_type, raw_code = (terms[field] for field in ('cnpj', 'rate_type', 'code'))
    if any(not isinstance(value, str) for value in (raw_cnpj, rate_type, raw_code)) or rate_type not in RATES:
        raise FinanceValidationError('Confira o emissor, o indexador e o código do CDB.')
    cnpj = canonical_cnpj(raw_cnpj.strip().upper()) if raw_cnpj.strip() else ''
    code = raw_code.strip().upper()
    if len(code) > 40 or any(not char.isprintable() for char in code):
        raise FinanceValidationError('Informe um código de até 40 caracteres.', field='fixed_code')
    rate = format(Decimal(decimal(terms['rate'], 'Taxa contratada', field='fixed_rate')).normalize(), 'f')
    if rate_type == 'cdi' and Decimal(rate) <= 0:
        raise FinanceValidationError('Informe uma taxa positiva para o percentual do CDI.', field='fixed_rate')
    product = asset_class_label(terms['product']) if family == 'private' else 'CDB'
    label = f"{product} · {issuer} · {rate.replace('.', ',')}{RATES[rate_type]} · {formatted_expiry}"
    if code:
        label += ' · ' + code
    # Instrument keys identify existing contracts across revisions.
    key_product = 'LGI' if product == 'LIG' else product
    return dict(name=label, asset_class=product, key=(key_product if family == 'private' else 'cdb', cnpj or issuer.casefold(), expiry.isoformat(),
                                                  rate_type, rate, code),
                expiry=expiry.isoformat(), issuer=issuer, cnpj=cnpj, rate=rate, rate_type=rate_type, code=code)


def registered_cdb(db, raw_code):
    code = raw_code.strip().upper()
    if not code or len(code)>40 or not code.isprintable():
        raise ValueError('Informe o código do CDB conforme o comprovante.')
    if not table_exists(db, 'investment_fixed_titles'):
        return {'matches': []}
    matches = db.execute("""
        SELECT DISTINCT t.terms FROM investment_fixed_titles t
        JOIN investment_assets a ON a.id=t.asset
        WHERE a.active=1 AND a.kind='CDB' AND UPPER(json_extract(t.terms, '$.code'))=?
        LIMIT 2
    """, (code,)).fetchall()
    if len(matches)>1:
        raise ValueError('Há mais de um cadastro para esse código. Confira os dados no comprovante.')
    if not matches:
        return {'matches': []}
    terms = json.loads(matches[0][0])
    return {'matches': [{key:terms[key] for key in ('issuer','cnpj','expiry','rate_type','rate')}]}


def fixed_asset(db, instrument, *, create=False):
    key = json.dumps(instrument['key'], ensure_ascii=False, separators=(',', ':'))
    exists = table_exists(db, 'investment_fixed_titles')
    if exists:
        match = db.execute('''SELECT a.id,a.active,a.kind FROM investment_fixed_titles t
                              JOIN investment_assets a ON a.id=t.asset WHERE t.instrument_key=?''', (key,)).fetchone()
        if match:
            asset, active, kind = match
            if not active or asset_class_label(kind) != instrument['asset_class']:
                raise FinanceValidationError('O cadastro do título está inativo ou mudou de classe.')
            if kind=='COE':
                raw,=db.execute('SELECT terms FROM investment_fixed_titles WHERE asset=?',(asset,)).fetchone()
                if json.loads(raw).get('expiry')!=instrument['expiry']:
                    raise FinanceValidationError('O vencimento diverge do certificado já cadastrado.',field='application_expiry')
            return asset
    if not create:
        return None
    name = instrument['name']
    if table_exists(db,'investment_assets') and db.execute('SELECT 1 FROM investment_assets WHERE name=?', (name,)).fetchone():
        if instrument.get('cnpj'):
            name += ' · ' + instrument['cnpj']
        existing = db.execute('SELECT 1 FROM investment_assets WHERE name=?', (name,)).fetchone()
        if existing:
            raise FinanceValidationError('Já existe um ativo com esse nome. Confira o cadastro ou informe o código do título.')
    asset = save(db, 'asset-add', dict(name=name, asset_class=instrument['asset_class']), asset_name_limit=250)['asset_id']
    if not exists:
        db.execute('''CREATE TABLE investment_fixed_titles(
                      asset INTEGER PRIMARY KEY REFERENCES investment_assets(id),
                      instrument_key TEXT NOT NULL UNIQUE, terms TEXT NOT NULL)''')
    terms = {field: value for field, value in instrument.items() if field not in ('key', 'quantity', 'name')}
    if instrument['asset_class'] in ('Outros ativos','PGBL','VGBL','COE','Ação no exterior'):
        # Rates, prices and expenses belong to each receipt, not to every holding of this asset.
        for field in ('fees_cents','principal_cents','correction','index','index_percent','annual_rate','exchange_rate','unit_price'):
            terms.pop(field,None)
    db.execute('INSERT INTO investment_fixed_titles VALUES(?,?,?)',
               (asset, key, json.dumps(terms, ensure_ascii=False)))
    return asset
