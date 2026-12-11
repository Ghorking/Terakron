"""r68: proventos em dinheiro publicados pela B3 (página pública de cada empresa) para os ativos da carteira.

Fonte: sistemaswebb3-listados.b3.com.br, GetListedSupplementCompany (dividendos, JCP e rendimentos com data-com,
data de pagamento e valor por ação; bonificações e desdobramentos em stockDividends). A quantidade é a posição ao
fim da data-com (último dia com direito) em cada conta. Nada é gravado aqui: a tela registra cada provento pelo
fluxo normal (investment-payout), com vínculo ou criação do crédito no Extrato.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from time import time
from urllib.request import Request, urlopen

from finance_validation import FinanceValidationError
from investment_settlement import table_exists

BASE = 'https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/CompanyCall/GetListedSupplementCompany/'
FUNDS = 'https://sistemaswebb3-listados.b3.com.br/fundsProxy/fundsCall/GetListedSupplementFunds/'
FUND_KINDS = {'FII': 7}
TYPES = {'DIVIDENDO': 'dividend', 'JRS CAP PROPRIO': 'jcp', 'RENDIMENTO': 'yield',
         'RESTITUICAO DE CAPITAL': 'restitution', 'RESTITUICAO CAPITAL': 'restitution', 'REST CAP DIN': 'restitution',
         'AMORTIZACAO': 'amortization'}
# Sufixo do ticker → trecho do ISIN da espécie (ON, PN, PNA, PNB, unit).
SPECIES = {'3': 'ACNOR', '4': 'ACNPR', '5': 'ACNPA', '6': 'ACNPB', '11': 'CDAM'}
JCP_TAX = Decimal('0.15')
_cache = {}


def _day(text):
    try:
        return datetime.strptime(text.strip(), '%d/%m/%Y').date()
    except (AttributeError, ValueError):
        return None


def supplement(issuer, fund_type=None):
    key = (issuer, fund_type)
    hit = _cache.get(key)
    if hit and time() - hit[0] < 6 * 3600:
        return hit[1]
    if fund_type:
        token = base64.b64encode(json.dumps({'cnpj': '0', 'identifierFund': issuer, 'typeFund': fund_type}).encode()).decode()
        url = FUNDS + token
    else:
        token = base64.b64encode(json.dumps({'issuingCompany': issuer, 'language': 'pt-br'}).encode()).decode()
        url = BASE + token
    with urlopen(Request(url, headers={'User-Agent': 'TeraKron'}), timeout=15) as response:
        body = response.read().decode('utf-8').strip()
    data = json.loads(body) if body else {}
    data = data[0] if isinstance(data, list) and data else (data if isinstance(data, dict) else {})
    _cache[key] = (time(), data)
    return data


def ticker_of(name, identifiers):
    code = (identifiers.get('ticker') or '').strip().upper()
    if not re.fullmatch(r'[A-Z]{4}\d{1,2}', code):
        found = re.search(r'\b([A-Z]{4}\d{1,2})\b', (name or '').upper())
        code = found.group(1) if found else ''
    return code


def holdings_at(db, asset, day):
    from investment_valuation import position_events
    held = {}
    for event in position_events(db, day.isoformat(), None, asset)[0]:
        when, rank, holder, _, units = event[:5]
        if when > day.isoformat():
            continue
        units = Decimal(str(units))
        held[holder] = units if rank == 1 else held.get(holder, Decimal(0)) + units
    return {holder: units for holder, units in held.items() if units > 0}


def registered(db, asset, account, kind, payment):
    """r69: devolve (entry_id, centavos) do provento já registrado (não excluído), ou None."""
    if not table_exists(db, 'investment_payouts'):
        return None
    live = (' AND NOT EXISTS (SELECT 1 FROM lifecycle_entries e WHERE e.id=p.entry_id AND e.deleted=1)'
            if table_exists(db, 'lifecycle_entries') else '')
    return db.execute('SELECT p.entry_id,p.cents FROM investment_payouts p WHERE p.asset=? AND p.cash_account=? '
                      'AND p.payout_type=? AND p.settlement_day=?' + live + ' ORDER BY p.entry_id LIMIT 1',
                      (asset, account, kind, payment)).fetchone()


def events(db, today, since=date(2026, 1, 1), only_asset=None):
    if not table_exists(db, 'investment_assets'):
        return {'rows': [], 'skipped': []}
    ids = {}
    if table_exists(db, 'investment_asset_identifiers'):
        for asset, field, value in db.execute('SELECT asset,field,value FROM investment_asset_identifiers'):
            ids.setdefault(asset, {})[field] = value
    assets = []
    for ident, name, kind in db.execute("SELECT id,name,kind FROM investment_assets WHERE active=1 AND kind IN ('Ação','BDR','FII')"):
        if only_asset is not None and ident != only_asset:
            continue
        code = ticker_of(name, ids.get(ident, {}))
        if code:
            assets.append((ident, name, code, (ids.get(ident, {}).get('isin') or '').upper(), FUND_KINDS.get(kind)))
    issuers = sorted({(code[:4], fund) for _, _, code, _, fund in assets})
    fetched, skipped = {}, []

    def load(issuer):
        try:
            return issuer, supplement(*issuer), None
        except Exception as error:  # rede ou formato: informa e segue com os demais
            return issuer, None, str(error)[:120]

    with ThreadPoolExecutor(max_workers=4) as pool:
        for issuer, data, error in pool.map(load, issuers):
            if data is None:
                skipped.append(dict(issuer=issuer[0], reason='B3 indisponível: ' + (error or '')))
            elif not data.get('cashDividends') and not data.get('code'):
                skipped.append(dict(issuer=issuer[0], reason='Não encontrado na B3'))
            fetched[issuer] = data or {}
    names = {}
    if table_exists(db, 'accounts'):
        names = dict(db.execute('SELECT id,name FROM accounts'))
    rows = []
    for asset, name, code, isin, fund in assets:
        data = fetched.get((code[:4], fund)) or {}
        species = None if fund else SPECIES.get(code[4:])
        for item in data.get('cashDividends') or []:
            kind = TYPES.get((item.get('label') or '').strip().upper())
            payment, com = _day(item.get('paymentDate')), _day(item.get('lastDatePrior'))
            item_isin = (item.get('isinCode') or '').upper()
            if not kind or not payment or not com or payment < since:
                continue
            if isin and item_isin != isin:
                continue
            if not isin and species and species not in item_isin:
                continue
            try:
                rate = Decimal((item.get('rate') or '0').replace('.', '').replace(',', '.'))
            except Exception:
                continue
            if rate <= 0 or com > today:
                continue
            for account, units in holdings_at(db, asset, com).items():
                gross = (rate * units).quantize(Decimal('0.01'), ROUND_HALF_UP)
                net = (gross * (1 - JCP_TAX)).quantize(Decimal('0.01'), ROUND_HALF_UP) if kind == 'jcp' else gross
                if net <= 0:
                    continue
                done = registered(db, asset, account, kind, payment.isoformat())
                # r69: a posição pode mudar depois (nota nova importada); o valor registrado diferente vira Divergente.
                rows.append(dict(asset=asset, asset_name=name, ticker=code, payout_type=kind, label=item.get('label'),
                                 com_day=com.isoformat(), payment_day=payment.isoformat(), rate=str(rate),
                                 quantity=format(units.normalize(), 'f'), account=account, account_name=names.get(account, str(account)),
                                 gross=str(gross), net=str(net), related=item.get('relatedTo') or '',
                                 registered=bool(done), entry_id=str(done[0]) if done else None,
                                 registered_net=f'{done[1] / 100:.2f}' if done else None,
                                 divergent=bool(done) and done[1] != int(net * 100)))
    stock = []
    for asset, name, code, isin, fund in assets:
        data = fetched.get((code[:4], fund)) or {}
        for item in data.get('stockDividends') or []:
            com = _day(item.get('lastDatePrior'))
            item_isin = (item.get('isinCode') or '').upper()
            if not com or com < since or (isin and item_isin != isin):
                continue
            stock.append(dict(asset=asset, ticker=code, label=(item.get('label') or '').title(), com_day=com.isoformat(),
                              factor=item.get('factor') or '', approved=item.get('approvedOn') or ''))
    rows.sort(key=lambda r: (r['payment_day'], r['ticker']))
    return {'rows': rows, 'stock': stock, 'skipped': skipped, 'source': 'B3 — dados públicos das companhias listadas', 'since': since.isoformat()}


_names = {}


def fund_name(issuer):
    try:
        found = (supplement(issuer, 7).get('fund') or '').strip()
    except Exception:
        return None
    return found.title() if found else None


def company_name(issuer):
    """Razão social da companhia na B3 (contato do provento); None se não achar. Consulta curta e em cache."""
    if issuer in _names:
        return _names[issuer]
    token = base64.b64encode(json.dumps({'language': 'pt-br', 'pageNumber': 1, 'pageSize': 60, 'company': issuer}).encode()).decode()
    url = BASE.replace('GetListedSupplementCompany', 'GetInitialCompanies') + token
    found = None
    with urlopen(Request(url, headers={'User-Agent': 'TeraKron'}), timeout=3) as response:
        body = response.read().decode('utf-8').strip()
    for item in (json.loads(body).get('results') or []) if body else []:
        if (item.get('issuingCompany') or '').upper() == issuer.upper():
            found = (item.get('tradingName') or item.get('companyName') or '').strip().title() or None
            break
    _names[issuer] = found
    return found
