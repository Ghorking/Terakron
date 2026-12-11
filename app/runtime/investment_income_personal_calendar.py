"""Public calendar for personal use in the single-user local installation."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from itertools import chain
from http.client import HTTPException
import json
import re
from threading import BoundedSemaphore
from time import time
from urllib.request import Request, urlopen

HOST = 'https://dadosb3.com/calendario-de-proventos'
CLASSES = {'Ação':'acao', 'FII':'fii', 'FIAGRO':'fii', 'FI-Infra':'fii', 'FIDC':'fii',
           'BDR':'bdr', 'ETF':'etf', 'ETF de renda fixa':'etf'}
KINDS = {'DIVIDENDO':'dividend', 'JCP':'jcp', 'RENDIMENTO':'yield', 'PROVENTO':'unclassified'}
_slots = BoundedSemaphore(2)


def parse_calendar(payload, month):
    if payload['mes']!=month or not isinstance(payload['por_pagamento'],list):
        raise ValueError('Competência divergente no calendário de proventos.')
    listed = payload.get('bdr_etf_pagamento', [])
    if not isinstance(listed, list):
        raise ValueError('Lista de BDRs e ETFs inválida no calendário de proventos.')
    regular = (row for row in payload['por_pagamento']
               if isinstance(row, dict) and row.get('classe') in ('acao', 'fii'))
    bdrs_and_etfs = (row for row in listed
                     if isinstance(row, dict) and row.get('classe') in ('bdr', 'etf')
                     and row.get('fonte') == 'b3')
    for row in chain(regular, bdrs_and_etfs):
        ticker, category = row.get('ticker'), row.get('classe')
        kind = KINDS.get(row.get('tipo'))
        if not ticker or not kind or row.get('evento')!='pagamento':
            continue
        if row.get('fonte') != ('cvm' if kind=='unclassified' else 'b3'):
            continue
        # For installments the published unit value may be the total of the notice.
        if row.get('pagamento')!=[row.get('data')]:
            continue
        try:
            cutoff = date.fromisoformat(row['data_com'])
            payment = date.fromisoformat(row['data'])
            amount = Decimal(str(row['valor']))
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
        if cutoff<=payment and payment.isoformat()[:7]==month and amount.is_finite() and 0<amount<=1_000_000:
            yield ticker, category, kind, cutoff, payment, amount


@lru_cache(maxsize=24)
def _month(month, window):
    url = f'{HOST}/{month}/pagamentos'
    with urlopen(Request(url, headers={'Accept':'application/json','User-Agent':'TeraKron Local'}),timeout=6) as response:
        body = response.read(1_000_001)
    if len(body)>1_000_000:
        raise ValueError('Calendário de proventos acima do limite.')
    payload = json.loads(body,parse_float=Decimal)
    return tuple(parse_calendar(payload,month))


def discover(assets, today):
    identifiers = {}
    collisions = set()
    for asset, item in assets.items():
        ticker, category = item.get('ticker',''), CLASSES.get(item['kind'])
        if not category or not re.fullmatch(r'[A-Z0-9]{4,12}',ticker):
            continue
        key = ticker, category
        if key in identifiers:
            collisions.add(key)
        identifiers[key] = asset
    for key in collisions:
        del identifiers[key]
    if not identifiers:
        return {}, False
    if not _slots.acquire(blocking=False):
        return {}, True
    end = today+timedelta(days=90)
    months = sorted({(today+timedelta(days=offset)).isoformat()[:7] for offset in range(91)})
    window = int(time())//3600
    def fetch(month):
        try:
            return month,_month(month,window)
        except (OSError, HTTPException, TypeError, KeyError, ValueError):
            return month,None
    found = {}
    failed = False
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for month, rows in pool.map(fetch,months):
                if rows is None:
                    failed = True
                    continue
                for ticker,category,kind,cutoff,payment,amount in rows:
                    asset = identifiers.get((ticker,category))
                    if asset is not None and today<payment<=end:
                        found[asset,kind,cutoff,payment,amount] = f'{HOST}/{month}/pagamentos'
    finally:
        _slots.release()
    return found, failed
