"""Receipt validation and identity matching for manual investment purchases."""

import json
import re
from decimal import Decimal, ROUND_HALF_UP, localcontext

from finance_validation import FinanceValidationError
from fixed_income_application import fixed_asset
from fund_registration import application_day, invested_cents
from investment_records import asset_identifiers, canonical_cnpj, decimal, save, text, validate_isin
from investment_settlement import table_exists


LISTED = {
    'stock': 'Ação', 'option': 'Opção', 'fii': 'FII', 'fiagro': 'FIAGRO', 'infra': 'FI-Infra',
    'fip': 'FIP', 'etf': 'ETF', 'etf-fixed': 'ETF de renda fixa', 'subscription': 'Direito de subscrição',
}
CONTRACTS = {'forward': 'Contrato a termo', 'futures': 'Mercado futuro'}
ALTERNATIVE = {'crypto': 'Criptomoeda', 'fx': 'Moeda', 'property': 'Imóvel', 'other': 'Outros ativos'}
ADDITIONAL = {'pgbl': 'PGBL', 'vgbl': 'VGBL', 'coe': 'COE', 'foreign_stock': 'Ação no exterior'}
CASH_KINDS = {'purchase': 'Aplicação', 'margin': 'Margem', 'adjustment': 'Ajuste', 'fees': 'Taxas'}


def token(value, field, limit):
    if not isinstance(value, str) or len(value.strip()) > limit or any(not char.isprintable() for char in value.strip()):
        raise FinanceValidationError('Confira o valor informado.', field=field)
    return ' '.join(value.split())


def positive(value, label, field):
    normalized = decimal(value, label, field=field)
    if Decimal(normalized) <= 0:
        raise FinanceValidationError(f'{label}: informe um número positivo.', field=field)
    return format(Decimal(normalized).normalize(), 'f')


def listed_identity(kind, code):
    if re.fullmatch(r'[A-Z]{2}[A-Z0-9]{9}[0-9]', code):
        validate_isin(code)
        return 'isin', code
    if kind in ('fip', 'infra', 'fiagro') and (len(code) == 14 or '/' in code):
        return 'cnpj', canonical_cnpj(code)
    if kind == 'fip':
        raise FinanceValidationError('Informe o CNPJ ou ISIN do FIP.', field='application_identifier')
    if not code:
        raise FinanceValidationError('Informe o identificador do ativo.', field='application_identifier')
    return 'ticker', asset_identifiers({'ticker': code})['ticker']


def read_asset_terms(data):
    terms = data.get('asset_terms')
    if type(terms) is not dict or data.get('fund_proof') or 'fixed_terms' in data:
        raise FinanceValidationError('Confira os dados do investimento.')
    kind = terms.get('kind')
    if not isinstance(kind, str):
        raise FinanceValidationError('Escolha o tipo de investimento.')
    common = {'kind', 'quantity', 'identifier', 'name'}
    optional = (
        {'stock': {'share_type'}, 'option': {'expiry'}, 'subscription': {'expiry', 'underlying'},
         'crypto': {'network', 'contract'}, 'property': {'office'}, 'forward': {'expiry', 'price', 'debit_kind'},
         'futures': {'expiry', 'price', 'debit_kind'}}.get(kind, set())
    )
    required = common | optional
    allowed = required | ({'isin'} if kind in LISTED else set())
    if kind == 'other':
        allowed |= {'expiry', 'correction', 'index', 'index_percent', 'annual_rate', 'fees'}
    if kind in ADDITIONAL:
        specific = {'pgbl': {'issuer_cnpj'}, 'vgbl': {'issuer_cnpj'}, 'coe': {'issuer_cnpj', 'expiry'},
                    'foreign_stock': {'exchange', 'currency', 'exchange_rate', 'unit_price'}}[kind]
        required |= specific
        allowed |= specific | {'fees'}
    if kind not in LISTED | CONTRACTS | ALTERNATIVE | ADDITIONAL or not required <= terms.keys() <= allowed:
        raise FinanceValidationError('Confira os campos próprios do tipo de investimento.')
    quantity = positive(terms['quantity'], 'Quantidade', 'quantity')
    code = token(terms['identifier'], 'application_identifier', 100)
    name = token(terms['name'], 'application_name', 100)
    expiry = terms.get('expiry')
    if expiry or kind in CONTRACTS or kind in ('option', 'coe'):
        expiry = application_day(expiry, 'application_expiry')
        if expiry < application_day(data['day']):
            raise FinanceValidationError('O vencimento deve ser igual ou posterior à operação.', field='application_expiry')
        expiry = expiry.isoformat()
    if kind in LISTED:
        field, value = listed_identity(kind, code.upper())
        identifiers = {field: value}
        isin = token(terms.get('isin', ''), 'application_identifier', 12).upper()
        if isin:
            validate_isin(isin)
            if field == 'isin' and value != isin:
                raise FinanceValidationError('O ISIN diverge do identificador selecionado.')
            identifiers['isin'] = isin
        category = LISTED[kind]
        if kind == 'stock':
            if terms['share_type'] not in ('Ação', 'BDR'):
                raise FinanceValidationError('Selecione Ação ou BDR.')
            category = terms['share_type']
        return dict(name=name or value, asset_class=category, identity=identifiers, quantity=quantity,
                    expiry=expiry, underlying=token(terms.get('underlying', ''), 'application_underlying', 40))
    if kind in CONTRACTS:
        debit_kind = terms['debit_kind']
        allowed = ('margin', 'adjustment', 'fees') if kind == 'futures' else ('purchase', 'margin', 'fees')
        if debit_kind not in allowed:
            raise FinanceValidationError('Selecione a natureza do débito efetivo.', field='application_debit_kind')
        code = asset_identifiers({'ticker': code})['ticker']
        if not code:
            raise FinanceValidationError('Informe o código do contrato.', field='application_identifier')
        if Decimal(quantity) != Decimal(quantity).to_integral_value():
            raise FinanceValidationError('Informe um número inteiro de contratos.', field='quantity')
        price = positive(terms['price'], 'Preço contratado', 'price')
        display = f"{code} · {application_day(expiry).strftime('%d/%m/%Y')}"
        return dict(name=display, asset_class=CONTRACTS[kind], key=(kind, code, expiry),
                    quantity=quantity, code=code, expiry=expiry, price=price, debit_kind=debit_kind)

    if kind == 'fx':
        if not re.fullmatch(r'[A-Z]{3}', code.upper()) or code.upper() == 'BRL':
            raise FinanceValidationError('Informe o código da moeda estrangeira, como USD.', field='application_identifier')
        return dict(name=code.upper(), asset_class=ALTERNATIVE[kind], key=(kind, code.upper()), quantity=quantity)
    if not name:
        raise FinanceValidationError('Informe o nome do ativo.', field='application_name')
    result = dict(name=name, asset_class=(ALTERNATIVE | ADDITIONAL)[kind], quantity=quantity)
    if kind == 'other' or kind in ADDITIONAL:
        raw_fees = terms.get('fees', '0')
        if not isinstance(raw_fees, str) or not re.fullmatch(r'[0-9]{1,12}(?:[.,][0-9]{1,2})?', raw_fees):
            raise FinanceValidationError('Confira os custos operacionais em reais e centavos.', field='fees')
        if 'fees' in terms:
            result['fees_cents'] = int(Decimal(raw_fees.replace(',', '.')) * 100)
    if kind in ADDITIONAL:
        if not code:
            raise FinanceValidationError('Informe o código do plano, certificado ou papel.', field='application_identifier')
        if kind == 'foreign_stock':
            market = token(terms['exchange'], 'exchange', 24).upper()
            currency = token(terms['currency'], 'currency', 3).upper()
            if not market or not re.fullmatch('[A-Z]{3}', currency) or currency == 'BRL':
                raise FinanceValidationError('Confira a bolsa e a moeda da negociação.')
            fx = positive(terms['exchange_rate'], 'Câmbio efetivo', 'exchange_rate')
            price = positive(terms['unit_price'], 'Preço na moeda de origem', 'price')
            with localcontext() as ctx:
                ctx.prec = 80
                expected = (Decimal(quantity)*Decimal(price)*Decimal(fx)*100).to_integral_value(rounding=ROUND_HALF_UP)
            if expected != invested_cents(data['invested_amount']):
                raise FinanceValidationError('O valor aplicado deve corresponder à quantidade × preço × câmbio efetivo.', field='invested_amount')
            result.update(exchange=market, currency=currency, exchange_rate=fx, unit_price=price,
                          key=(kind, market, code.upper(), currency), name=f'{name} · {code.upper()} · {market} · {currency}')
        else:
            issuer = canonical_cnpj(token(terms['issuer_cnpj'], 'issuer_cnpj', 18).upper())
            if not issuer:
                raise FinanceValidationError('Informe o CNPJ do emissor.', field='issuer_cnpj')
            result.update(issuer_cnpj=issuer, key=(kind, issuer, code.upper()), name=f'{ADDITIONAL[kind]} · {name} · {code.upper()} · {issuer}')
            if expiry:
                result['expiry'] = expiry
        result['reference'] = code
        return result
    if kind == 'other':
        mode = terms.get('correction', 'manual')
        if mode not in ('manual', 'auto'):
            raise FinanceValidationError('Selecione o modo de atualização do valor.')
        if expiry:
            result['expiry'] = expiry
        if mode == 'auto':
            index = terms.get('index')
            if index not in ('CDI', 'Selic', 'IPCA', 'Prefixado'):
                raise FinanceValidationError('Escolha o indexador.', field='index')
            rate = decimal(terms.get('annual_rate') or '0', 'Taxa prefixada anual', field='annual_rate')
            pct = '0' if index == 'Prefixado' else positive(terms.get('index_percent'), 'Percentual do indexador', 'index_percent')
            if index == 'Prefixado' and (Decimal(rate) <= 0 or terms.get('index_percent')):
                raise FinanceValidationError('Confira a taxa anual do contrato prefixado.', field='annual_rate')
            result.update(correction=mode, index=index, index_percent=pct, annual_rate=rate)
        elif any(terms.get(key) for key in ('index', 'index_percent', 'annual_rate')):
            raise FinanceValidationError('As taxas dependem da atualização automática.')
    if kind == 'crypto':
        network = token(terms['network'], 'application_network', 55)
        contract = token(terms['contract'], 'application_contract', 100)
        if contract and not network:
            raise FinanceValidationError('Informe a rede do contrato.', field='application_network')
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9.-]{0,19}', code.upper()):
            raise FinanceValidationError('Informe o símbolo da criptomoeda.', field='application_identifier')
        contract_key = contract.lower() if re.fullmatch(r'0x[0-9a-fA-F]{40}', contract) else contract
        abbreviated = contract[:10]+'…'+contract[-8:] if len(contract)>22 else contract
        detail = ' · '.join(value for value in (code.upper(), network, abbreviated) if value)
        result.update(name=f'{name} · {detail}', key=(kind, network.casefold(), contract_key or code.upper()),
                      symbol=code.upper(), network=network, contract=contract)
    elif kind == 'property':
        code = token(code, 'application_identifier', 40)
        office = token(terms['office'], 'application_office', 80)
        if bool(code) != bool(office):
            raise FinanceValidationError('Informe a matrícula junto com o cartório.', field='application_office')
        if code:
            result['name'] = f'{name} · {code} · {office}'
        result.update(key=(kind, office.casefold(), (code or name).casefold()), registration=code, office=office)
    else:
        if code:
            result['name'] = f'{name} · {code}'
        result.update(key=(kind, (code or name).casefold()), reference=code)
    return result


def identify_asset(db, instrument, *, create=False):
    if 'identity' not in instrument:
        return fixed_asset(db, instrument, create=create)
    identifiers = instrument['identity']
    field, value = next(iter(identifiers.items()))
    kind = instrument['asset_class']
    equivalent = ('ETF', 'ETF de renda fixa') if kind in ('ETF', 'ETF de renda fixa') else (kind,)
    if table_exists(db, 'investment_asset_identifiers'):
        candidates = set()
        for key, code in identifiers.items():
            rows = db.execute('''SELECT a.id,a.active,a.kind FROM investment_asset_identifiers i
                                 JOIN investment_assets a ON a.id=i.asset WHERE i.field=? AND i.value=?''',
                              (key, code)).fetchall()
            if key != 'cnpj' and any(row[2] not in equivalent for row in rows):
                raise FinanceValidationError('O identificador está ligado a um ativo de outro tipo. Confira o cadastro.')
            candidates.update(row for row in rows if row[2] in equivalent)
        if candidates:
            if len(candidates) != 1 or not next(iter(candidates))[1]:
                raise FinanceValidationError('Há um cadastro inativo ou mais de um ativo com esse identificador.')
            asset = next(iter(candidates))[0]
            existing = dict(db.execute('SELECT field,value FROM investment_asset_identifiers WHERE asset=?',(asset,)))
            if any(key in existing and existing[key]!=code for key,code in identifiers.items()):
                raise FinanceValidationError('Os identificadores divergem do cadastro deste ativo.')
            expiry = instrument.get('expiry')
            if expiry and kind in ('Opção','Direito de subscrição') and table_exists(db,'investment_receipt_terms'):
                if db.execute('''SELECT 1 FROM investment_receipt_terms WHERE asset=?
                                 AND json_extract(terms,'$.expiry')<>? LIMIT 1''',(asset,expiry)).fetchone():
                    raise FinanceValidationError('O código já foi usado para outra série ou vencimento. Confira o identificador.')
            if create:
                db.executemany('INSERT INTO investment_asset_identifiers(asset,field,value) VALUES(?,?,?)',
                               [(asset,key,code) for key,code in identifiers.items() if key not in existing])
            return asset
    if not create:
        return None
    name = instrument['name']
    if name != value and table_exists(db,'investment_assets') and db.execute(
            'SELECT 1 FROM investment_assets WHERE name=?', (name,)).fetchone():
        name += ' · ' + value
    return save(db,'asset-add',dict(name=name,asset_class=kind,**identifiers),asset_name_limit=250)['asset_id']


def record_terms(db, data, asset, instrument):
    db.execute('''CREATE TABLE IF NOT EXISTS investment_receipt_terms(
                  account INTEGER NOT NULL, asset INTEGER NOT NULL, day TEXT NOT NULL, terms TEXT NOT NULL,
                  PRIMARY KEY(account,asset,day), FOREIGN KEY(account,asset,day)
                  REFERENCES investment_positions(account,asset,day))''')
    db.execute('CREATE INDEX IF NOT EXISTS investment_receipt_terms_asset ON investment_receipt_terms(asset)')
    db.execute('INSERT INTO investment_receipt_terms VALUES(?,?,?,?)',
               (int(data['account']),asset,data['day'],json.dumps(instrument,ensure_ascii=False)))
