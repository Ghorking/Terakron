"""Resolve previously unseen fund ISINs against instrument and registry data."""
from functools import lru_cache
import json
import re
from threading import BoundedSemaphore
from time import time
from unicodedata import normalize
from urllib.request import Request, urlopen

from fund_registration import find_cvm, find_cvm_names

OPENFIGI_URL = 'https://api.openfigi.com/v3/mapping'
_lookup_slots = BoundedSemaphore(1)

# Published documents that explicitly contain both identifiers, including
# older names that may still be used by instrument registries.
PUBLISHED_IDENTIFIERS = {
    'BR04F8CTF000': ('36318479000156',
        'https://cgcompass.com/wp-content/uploads/brasil/Fact%20Sheet%20-%20Carta%20Mensual/Compass%20Yield%2030%20FI%20RF%20CP%20LP/L%C3%A2mina%20Compass%20Yield%2030%20Outubro%2024.pdf'),
    'BRDIVSCTF003': ('58390457000130',
        'https://www.sparta.com.br/uploads/DIVS11_Oferta02_Prospecto_20250718.pdf'),
}


def exact_name(value):
    if not isinstance(value,str):
        return ''
    return ' '.join(re.findall(r'[A-Z0-9]+',normalize('NFKD',value).encode('ascii','ignore').decode().upper()))


@lru_cache(maxsize=256)
def instrument_names(isin, hour):
    body = json.dumps([{'idType':'ID_ISIN','idValue':isin,'includeUnlistedEquities':True}]).encode()
    request = Request(OPENFIGI_URL,data=body,headers={'Content-Type':'application/json'})
    if not _lookup_slots.acquire(blocking=False):
        raise RuntimeError('Consulta ao catálogo ISIN ocupada.')
    try:
        with urlopen(request,timeout=8) as response:
            payload=response.read(131073)
    finally:
        _lookup_slots.release()
    if len(payload)>131072:
        raise RuntimeError('Resposta do catálogo ISIN acima do limite.')
    response=json.loads(payload)
    if not isinstance(response,list) or len(response)!=1 or not isinstance(response[0],dict):
        raise RuntimeError('Resposta inesperada do catálogo ISIN.')
    entry=response[0]
    if 'error' in entry:
        raise RuntimeError('Catálogo ISIN temporariamente indisponível.')
    rows=entry.get('data',[])
    if not isinstance(rows,list):
        raise RuntimeError('Resultado inválido do catálogo ISIN.')
    types={'mutual fund','open-end fund','closed-end fund','etf','fund'}
    return frozenset(exact_name(row.get('name')) for row in rows
        if isinstance(row,dict) and row.get('exchCode')=='BZ'
        and any(str(row.get(field,'')).casefold() in types for field in ('securityType','securityType2'))) - {''}


def find_isin(isin):
    if not isin.startswith('BR'):
        return None
    published=PUBLISHED_IDENTIFIERS.get(isin)
    if published:
        cnpj,url=published
        fund=find_cvm(cnpj)
        return dict(fund,isin=isin,source='Documento do gestor e CVM',source_url=url) if fund else None
    names=instrument_names(isin,int(time())//3600)
    if not names:
        return None
    fund=find_cvm_names(names,exact_name)
    return dict(fund,isin=isin,source='OpenFIGI e CVM') if fund else None
