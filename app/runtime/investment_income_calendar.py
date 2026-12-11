"""Announced cash events with an explicit payment date and entitlement date."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
import json
import os
import re
from threading import BoundedSemaphore
from time import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from investment_settlement import table_exists
from note_market import folded

HOST = 'https://brapi.dev/api/v2'
FREE_FIIS = {'MXRF11', 'HGLG11'}
FUND_CLASSES = {'Fundo', 'Fundo de renda fixa', 'Fundo multimercado', 'Fundo de ações', 'Fundo cambial', 'FMP-FGTS', 'FIAGRO', 'FI-Infra',
                'FIP', 'FIDC', 'ETF', 'ETF de renda fixa'}
LABELS = {'DIVIDENDO':'dividend', 'DIVIDENDOS':'dividend', 'JCP':'jcp', 'JSCP':'jcp',
          'JUROS SOBRE CAPITAL PROPRIO':'jcp', 'JUROS SOBRE O CAPITAL PROPRIO':'jcp',
          'RENDIMENTO':'yield', 'RENDIMENTOS':'yield', 'JUROS':'yield', 'CUPOM':'yield'}
_slots = BoundedSemaphore(2)


def instruments(db):
    if not table_exists(db, 'investment_asset_identifiers'):
        return {}
    assets = defaultdict(dict)
    for asset, name, kind, field, value in db.execute('''
        SELECT a.id,a.name,a.kind,i.field,i.value FROM investment_assets a
        JOIN investment_asset_identifiers i ON i.asset=a.id
        WHERE i.field IN ('ticker','cnpj','isin') ORDER BY a.id,i.field'''):
        assets[asset].update({'id':asset, 'name':name, 'kind':kind, field:value})
    return dict(assets)


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ].*)?', value):
        raise ValueError('Data do evento inválida.')
    return date.fromisoformat(value[:10])


def events(payload, route, field, identifiers, today, end):
    allowed = set(identifiers)
    if route == 'stocks':
        rows = (dict(event, symbol=result.get('symbol'))
                for result in payload['results']
                for event in result['data']['cashDividends']
                if result.get('symbol') == result.get('requestedSymbol'))
    else:
        rows = iter(payload['dividends'])
    for row in rows:
        identity = re.sub(r'[^0-9]', '', str(row.get('cnpj',''))) if field=='cnpjs' else row.get('symbol')
        kind = LABELS.get(folded(str(row.get('label',''))))
        if identity not in allowed or not kind or re.search(
                r'backfill|monthly|informe mensal|estimad', str(row.get('remarks','')), re.I):
            continue
        try:
            cutoff = _date(row.get('lastDatePrior'))
            paid = _date(row.get('paymentDate'))
            announced = row.get('approvedOn') or row.get('declaredDate')
            if not cutoff <= paid or not today < paid <= end or (announced and _date(announced)>today):
                continue
            if row.get('exDate') and _date(row['exDate'])<cutoff:
                continue
            # Stock and FII rates used for charts may have been adjusted.
            raw = row.get('rawRate') if route != 'funds' else row.get('rawRate', row.get('rate'))
            unit = Decimal(str(raw))
            if not unit.is_finite() or not Decimal('0.000000000001') <= unit <= 1_000_000:
                continue
        except (ValueError, InvalidOperation):
            continue
        yield identity, kind, cutoff, paid, unit, row.get('isinCode')


@lru_cache(maxsize=128)
def _query(route, field, identifiers, today, window, token):
    end = today + timedelta(days=90)
    params = {field:','.join(identifiers), 'startDate':today.isoformat(), 'endDate':end.isoformat()}
    if route == 'stocks':
        params['includeRaw'] = 'true'
    headers = {'Accept':'application/json', 'User-Agent':'TeraKron'}
    if token:
        headers['Authorization'] = 'Bearer '+token
    result = set()
    for page in range(1,5):
        if route == 'funds':
            params.update(page=page, limit=100)
        with urlopen(Request(f'{HOST}/{route}/dividends?'+urlencode(params), headers=headers), timeout=5) as response:
            body = response.read(1_000_001)
        if len(body)>1_000_000:
            raise ValueError('Resposta do calendário excede o limite.')
        payload = json.loads(body, parse_float=Decimal)
        result.update(events(payload, route, field, identifiers, today, end))
        if route != 'funds' or not payload['pagination']['hasNextPage']:
            return result
    raise ValueError('Calendário incompleto.')


def discover(assets, today):
    token = os.getenv('TERAKRON_BRAPI_TOKEN', '').strip()
    groups = defaultdict(lambda: defaultdict(list))
    for asset, info in assets.items():
        kind, ticker, cnpj = info['kind'], info.get('ticker',''), info.get('cnpj','')
        if kind in {'Ação','BDR','FII'} and re.fullmatch(r'[A-Z0-9]{4,12}', ticker):
            route = 'fii' if kind=='FII' else 'stocks'
            if token or (route=='fii' and ticker in FREE_FIIS):
                groups[route,'symbols'][ticker].append(asset)
        elif kind in FUND_CLASSES and token:
            if re.fullmatch(r'[A-Z0-9]{4,12}', ticker):
                groups['funds','symbols'][ticker].append(asset)
            elif re.fullmatch(r'\d{14}', cnpj):
                groups['funds','cnpjs'][cnpj].append(asset)
    requests = []
    covered = set()
    for (route,field), catalog in sorted(groups.items()):
        identifiers = sorted(key for key, ids in catalog.items() if len(ids)==1)
        for start in range(0, len(identifiers), 10):
            batch = tuple(identifiers[start:start+10])
            requests.append((route,field,batch))
    if not requests:
        return set(), dict(covered=0, configured=bool(token), unavailable=False)
    if not _slots.acquire(blocking=False):
        return set(), dict(covered=0, configured=bool(token), unavailable=True)
    window = int(time())//3600
    def fetch(query):
        try:
            return _query(*query,today,window,token)
        except (OSError, ValueError, KeyError, TypeError):
            return None
    found = set()
    failed = len(requests)>12
    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            for (route,field,batch), rows in zip(requests[:12],executor.map(fetch,requests[:12])):
                if rows is None:
                    failed = True
                    continue
                catalog = groups[route,field]
                covered.update(catalog[key][0] for key in batch)
                for identity,kind,cutoff,paid,unit,isin in rows:
                    asset, = catalog[identity]
                    known_isin = assets[asset].get('isin')
                    if not known_isin or not isin or known_isin==isin:
                        found.add((asset,kind,cutoff,paid,unit))
    finally:
        _slots.release()
    return found, dict(covered=len(covered), configured=bool(token), unavailable=failed)


def calendar(assets, today):
    from investment_income_personal_calendar import discover as personal_calendar
    events, coverage = discover(assets,today)
    personal = os.getenv('TERAKRON_LOCAL_PERSONAL_INCOME_CALENDAR')=='1'
    coverage['personal'] = personal
    if not personal:
        return {event:None for event in events},coverage
    local, unavailable = personal_calendar(assets,today)
    coverage['unavailable'] |= unavailable
    selected = {event:None for event in events}
    preferred = {event[:4] for event in events}
    combined = {event[:1]+event[2:4] for event in set(local)|events if event[1]!='unclassified'}
    for event,origin in local.items():
        if event[:4] not in preferred and (event[1]!='unclassified' or event[:1]+event[2:4] not in combined):
            selected[event] = origin
    return selected,coverage
