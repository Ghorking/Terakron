"""Resolve fund identity and record the initial position in one transaction."""
import base64
from datetime import date
from decimal import Decimal, ROUND_HALF_UP, localcontext
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest, digest
from io import BytesIO
import json
import re
from secrets import token_bytes
from time import time
from threading import BoundedSemaphore
from urllib.request import urlopen
from zipfile import ZipFile

from finance_validation import FinanceValidationError
from fund_quotes import (MAX_DOWNLOAD, REGISTRY_URL, QuoteSelectionRequired,
                         application_fund_quote, registry_rows)
from investment_records import FUND_CLASSES, canonical_cnpj, decimal, save, validate_isin

_key = token_bytes(32)
_download_slots = BoundedSemaphore(2)


@lru_cache(maxsize=1)
def registry_payload(period):
    if not _download_slots.acquire(blocking=False):
        raise RuntimeError('Consulta ao cadastro de fundos ocupada.')
    try:
        with urlopen(REGISTRY_URL, timeout=12) as response:
            payload = response.read(MAX_DOWNLOAD + 1)
    finally:
        _download_slots.release()
    if len(payload) > MAX_DOWNLOAD:
        raise ValueError('Cadastro da CVM acima do limite da consulta.')
    return payload


def normalize(identifier):
    value = identifier.strip().upper()
    if len(value) == 12:
        validate_isin(value)
        return 'isin', value
    return 'cnpj', canonical_cnpj(value)


def registered(db, field, value):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='investment_asset_identifiers'").fetchone():
        return None
    rows = db.execute('''SELECT a.id, a.name, a.kind, a.active FROM investment_assets a
        JOIN investment_asset_identifiers i ON i.asset=a.id WHERE i.field=? AND i.value=?''',
        (field, value)).fetchall()
    if len(rows) > 1:
        raise ValueError('Há mais de um ativo com este código. Confira os cadastros existentes.')
    if not rows:
        return None
    asset, name, kind, active = rows[0]
    if not active or kind not in FUND_CLASSES:
        raise ValueError('O código está ligado a um cadastro inativo ou de outra classe.')
    ids = dict(db.execute('SELECT field,value FROM investment_asset_identifiers WHERE asset=?',(asset,)))
    return dict(asset_id=asset, name=name, asset_class=kind, source='Cadastro de ativos', **ids)


def classify(row):
    category = (row.get('Classificacao') or '').strip().casefold()
    families = {'ações':'Fundo de ações', 'cambial':'Fundo cambial', 'fmp-fgts':'FMP-FGTS'}
    if category in families:
        return families[category]
    if not category:
        category = (row.get('Classificacao_Anbima') or '').strip().casefold()
        if category in families:
            return families[category]
    if 'multimercado' in category:
        return 'Fundo multimercado'
    if 'renda fixa' in category:
        return 'Fundo de renda fixa'
    return 'Fundo'


def find_cvm(cnpj):
    with ZipFile(BytesIO(registry_payload(int(time())//3600))) as archive:
        digits = str.maketrans('', '', './-')
        def classes():
            return registry_rows(archive, 'registro_classe.csv',
                {'CNPJ_Classe','ID_Registro_Fundo','Denominacao_Social','Situacao'})

        matches = [r for r in classes() if r['CNPJ_Classe'].upper().translate(digits) == cnpj]
        if not matches:
            funds = registry_rows(archive, 'registro_fundo.csv',
                {'CNPJ_Fundo','ID_Registro_Fundo','Denominacao_Social','Situacao'})
            matches = [r for r in funds if r['CNPJ_Fundo'].upper().translate(digits) == cnpj]
            if len(matches)==1 and not inactive(matches[0]):
                children = [r for r in classes() if r['ID_Registro_Fundo']==matches[0]['ID_Registro_Fundo']
                            and r['CNPJ_Classe'] and not inactive(r)]
                if len(children)>1:
                    raise ValueError('O fundo tem mais de uma classe. Informe o CNPJ da classe de cotas.')
                if children and children[0]['CNPJ_Classe'].upper().translate(digits) != cnpj:
                    return dict(name=children[0]['Denominacao_Social'].strip(), asset_class=classify(children[0]),
                                cnpj=canonical_cnpj(children[0]['CNPJ_Classe'].strip().upper()), source='CVM')
        if len(matches)>1:
            raise ValueError('O cadastro da CVM retornou mais de um fundo para este código.')
        if not matches or inactive(matches[0]):
            return None
        return dict(name=matches[0]['Denominacao_Social'].strip(),
                    asset_class=classify(matches[0]), cnpj=cnpj, source='CVM')


def inactive(row):
    return 'cancelad' in row['Situacao'].casefold() or bool(row.get('Data_Cancelamento'))


def find_cvm_names(names, normalize_name):
    matches=set()
    with ZipFile(BytesIO(registry_payload(int(time())//3600))) as archive:
        for file,field in (('registro_classe.csv','CNPJ_Classe'),('registro_fundo.csv','CNPJ_Fundo')):
            for row in registry_rows(archive,file,{field,'Denominacao_Social','Situacao'}):
                if row[field] and normalize_name(row['Denominacao_Social']) in names:
                    matches.add(canonical_cnpj(row[field].strip().upper()))
    if not matches or len(matches)>2:
        return None
    # The parent and its single class may share a denomination and resolve to
    # the same class. A name pointing to distinct classes is ambiguous.
    found = [find_cvm(cnpj) for cnpj in sorted(matches)]
    if all(found) and len({fund['cnpj'] for fund in found})==1:
        return found[0]
    return None


def issue(fund, token, workspace):
    body = json.dumps([workspace, sha256(token.encode()).hexdigest(), int(time())+900, fund],
                      ensure_ascii=False, separators=(',',':')).encode()
    return base64.urlsafe_b64encode(body + digest(_key,body,'sha256')).decode()


def verify(proof, token, workspace):
    try:
        if not isinstance(proof,str) or len(proof)>4096:
            raise ValueError
        raw = base64.b64decode(proof, altchars=b'-_', validate=True)
        body, signature = raw[:-32], raw[-32:]
        if not compare_digest(digest(_key,body,'sha256'),signature):
            raise ValueError
        scope, session, expiration, fund = json.loads(body)
        if scope!=workspace or session!=sha256(token.encode()).hexdigest() or expiration<int(time()):
            raise ValueError
        return fund
    except (TypeError,ValueError):
        raise FinanceValidationError('Busque o fundo novamente para confirmar a posição.',field='identifier') from None


def quote_on_application(values, token, workspace):
    from account_dates import today_in_sao_paulo
    fund = verify(values['fund_proof'],token,workspace)
    day = application_day(values['day'])
    if day>today_in_sao_paulo():
        raise FinanceValidationError('Informe uma data da aplicação até hoje.',field='day')
    if not fund.get('cnpj'):
        return {'quote':None,'message':'O fundo não tem CNPJ vinculado. Informe a cota do comprovante.'}
    try:
        quote = application_fund_quote(fund['cnpj'],day,int(time())//300)
    except QuoteSelectionRequired:
        return {'quote':None,'message':'Há mais de uma subclasse com cotação nesta data. Informe a cota do comprovante.'}
    return {'quote':quote,'message':'' if quote else 'Sem cotação para esta data. Informe a cota do comprovante.'}


def application_day(value, field='day'):
    try:
        day = date.fromisoformat(value)
        if day.isoformat()==value:
            return day
    except (TypeError,ValueError):
        pass
    raise FinanceValidationError('Informe uma data válida.',field=field)


def invested_cents(amount):
    if not isinstance(amount,str) or not re.fullmatch(r'[0-9]{1,12}(?:[.,][0-9]{1,2})?',amount):
        raise FinanceValidationError('Informe o valor investido em reais e centavos.',field='invested_amount')
    invested=int(Decimal(amount.replace(',','.'))*100)
    if invested<=0:
        raise FinanceValidationError('Informe um valor investido positivo.',field='invested_amount')
    return invested


def application_average(invested, quantity):
    with localcontext() as context:
        context.prec=60
        return format((Decimal(invested)/100/quantity).quantize(
            Decimal('0.000000000001'),rounding=ROUND_HALF_UP),'f')


def record_application(db, position, asset, invested, reference_quote='', settlement=None):
    save(db,'position-add',dict(position,asset=asset))
    if invested is not None:
        db.execute('''CREATE TABLE IF NOT EXISTS investment_fund_applications(
            account INTEGER NOT NULL, asset INTEGER NOT NULL, day TEXT NOT NULL,
            invested_cents INTEGER NOT NULL CHECK(invested_cents>0), reference_quote TEXT NOT NULL, settlement_day TEXT,
            PRIMARY KEY(account,asset,day), FOREIGN KEY(account,asset,day)
            REFERENCES investment_positions(account,asset,day))''')
        db.execute('INSERT INTO investment_fund_applications VALUES(?,?,?,?,?,?)',
                   (int(position['account']),asset,position['day'],invested,reference_quote,settlement))
    return dict(saved=True, asset_id=asset)


def save_position(db, values, token, workspace):
    fund = verify(values['fund_proof'], token, workspace)
    position = {key:values[key] for key in ('account','day','quantity')}
    quantity = Decimal(decimal(position['quantity'],'Quantidade',field='quantity'))
    if quantity<=0:
        raise FinanceValidationError('Informe uma quantidade de cotas positiva.',field='quantity')
    invested=None
    if 'invested_amount' in values:
        invested=invested_cents(values['invested_amount'])
        raw_quote = values.get('reference_quote') or ''
        if raw_quote or not values.get('cash_choice'):
            raw_quote=decimal(raw_quote,'Cotação por cota',field='price')
            if Decimal(raw_quote)<=0:
                raise FinanceValidationError('Informe uma cotação positiva.',field='reference_quote')
        day=application_day(position['day'])
        settlement=values.get('settlement_day') or None
        if settlement and application_day(settlement,'settlement_day')<day:
            raise FinanceValidationError('A liquidação deve ser na data da aplicação ou depois.',field='settlement_day')
        position['average_price']=application_average(invested, quantity)
    else:
        position['average_price']=decimal(values.get('average_price'),'Preço médio',field='price')
        if Decimal(position['average_price'])<=0:
            raise FinanceValidationError('Informe um preço médio positivo.',field='average_price')
    matches = [registered(db,field,fund[field]) for field in ('cnpj','isin') if fund.get(field)]
    matches = [item for item in matches if item is not None]
    if len({item['asset_id'] for item in matches})>1:
        raise FinanceValidationError('CNPJ e ISIN estão ligados a ativos diferentes. Confira os cadastros.')
    match = matches[0] if matches else None
    if fund.get('asset_id') and (not match or match['asset_id']!=fund['asset_id']):
        raise FinanceValidationError('O cadastro do fundo mudou. Faça a busca novamente.')
    if match and fund.get('isin') and match.get('isin') and fund['isin']!=match['isin']:
        raise FinanceValidationError('O fundo cadastrado está vinculado a outro ISIN. Confira a classe de cotas.')
    asset = match['asset_id'] if match else save(db,'asset-add',
        {key:fund[key] for key in ('name','asset_class','cnpj','isin','ticker') if key in fund},
        asset_name_limit=250)['asset_id']
    if match and fund.get('isin') and not match.get('isin'):
        revision,=db.execute('SELECT revision FROM investment_assets WHERE id=?',(asset,)).fetchone()
        save(db,'asset-edit',dict(asset=asset,name=match['name'],revision=str(revision),isin=fund['isin']),
             asset_name_limit=250)
    return record_application(db, position, asset, invested,
                              raw_quote if invested is not None else '', settlement if invested is not None else None)
