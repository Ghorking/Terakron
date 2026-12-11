"""Read dated market references for the investment type selector."""
import csv
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from io import StringIO
import json
import re
from threading import BoundedSemaphore
from time import time
from urllib.parse import urlencode
from urllib.request import urlopen

from account_dates import today_in_sao_paulo
from b3_closing_quotes import bundled_prices, online_prices
from fund_registration import application_day
from investment_records import validate_isin
from note_market import daily, folded

LISTED_TYPES = {'stock','option','fii','fiagro','etf','etf-fixed','subscription'}
TREASURY_CSV = ('https://www.tesourotransparente.gov.br/ckan/dataset/df56aa42-484a-4a59-8184-7676580c81e3/'
                'resource/796d2059-14e9-44e3-80c9-2d9e30b405c1/download/precotaxatesourodireto.csv')
PTAX_URL = ('https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/'
            'CotacaoMoedaDia(moeda=@moeda,dataCotacao=@dataCotacao)')
_slots = BoundedSemaphore(2)


def download(url, limit):
    with urlopen(url,timeout=10) as response:
        payload=response.read(limit+1)
    if len(payload)>limit:
        raise RuntimeError('Arquivo público excede o limite da consulta.')
    return payload


def positive(value):
    try:
        number=Decimal(str(value).strip().replace(',','.'))
    except InvalidOperation:
        return None
    return format(number,'f') if number.is_finite() and number>0 else None


def listed(kind, code, day, window):
    code=code.upper()
    if kind=='option' and len(code)==12:
        raise ValueError('Informe o ticker da série da opção.')
    if len(code)==12:
        validate_isin(code)
    elif not re.fullmatch(r'[A-Z0-9]{4,6}[A-Z0-9]{1,6}',code):
        raise ValueError('Informe um ticker ou ISIN válido.')
    records=daily(day)
    keys=[ticker for ticker,item in records.items() if item[2]==code] if len(code)==12 else [code]
    result={}
    for ticker in keys:
        if ticker not in records:
            continue
        row=records[ticker]
        if ticker.endswith('F') and ticker[:-1] in records and records[ticker[:-1]][2]==row[2]:
            ticker=ticker[:-1]
            row=records[ticker]
        issuer,species,isin,origin=row[:4]
        category=row[4] if len(row)>4 else ''
        species_code=species.split()[0].upper()
        if category=='Opção':
            asset_class='Opção' if kind=='option' else ''
        elif kind=='stock' and re.fullmatch(r'[A-Z0-9]{4}[0-9]{1,2}',ticker):
            if species_code.startswith('DR'):
                asset_class='BDR'
            else:
                asset_class='Ação' if species_code.startswith(('ON','PN','UNT')) else ''
        elif kind in ('etf','etf-fixed') and category=='ETF' and species_code in ('CI','F11') and ticker.endswith('11'):
            asset_class='ETF'
        elif (kind,category) in {('fii','FII'),('fiagro','FIAGRO')}:
            asset_class=category
        elif kind=='subscription' and species_code.startswith(('DIR','REC')):
            asset_class='Direito de subscrição'
        else:
            asset_class=''
        if not asset_class:
            continue
        item=dict(ticker=ticker,isin=isin,name=issuer,asset_class=asset_class,source=origin,day=day)
        if asset_class=='Opção':
            item.pop('isin')
            item.update(option_type=row[5],expiry=row[6])
        result[ticker]=item
    if not result or len(result)>10:
        return []
    values=sorted(result.values(),key=lambda row:row['ticker'])
    if kind == 'option':
        prices = online_prices(day, window, options=True)
        for item in values:
            key = item['ticker'], records[item['ticker']][2]
            if quote := prices.get(key):
                item['reference'], item['quote_source'] = quote
    else:
        prices=bundled_prices().get(day,{})
        remote={}
        if any((item['ticker'],item['isin']) not in prices for item in values):
            remote=online_prices(day,window)
        for item in values:
            key=item['ticker'],item['isin']
            if quote:=prices.get(key) or remote.get(key):
                item['reference'],item['quote_source']=quote
    return values


@lru_cache(maxsize=1)
def treasury_data(period):
    return download(TREASURY_CSV,32*1024*1024)


def treasury(title, expiry, day, window):
    csv_day=date.fromisoformat(day).strftime('%d/%m/%Y')
    selected=application_day(expiry,'expiry') if expiry else None
    wanted=folded(title)
    named_year=re.search(r' ([0-9]{4})$',wanted)
    if named_year:
        wanted=wanted[:named_year.start()]
        if selected and selected.year!=int(named_year[1]):
            raise ValueError('O ano do título diverge do vencimento informado.')
    if not wanted:
        raise ValueError('Informe o tipo de título do Tesouro.')
    with StringIO(treasury_data(int(time())//3600).decode('utf-8-sig')) as stream:
        rows=csv.DictReader(stream,delimiter=';')
        columns={'Tipo Titulo','Data Vencimento','Data Base','PU Compra Manha','PU Venda Manha'}
        if not columns.issubset(rows.fieldnames or ()):
            raise RuntimeError('Formato do arquivo do Tesouro Direto indisponível.')
        matches = set()
        for row in rows:
            if row['Data Base']!=csv_day or folded(row['Tipo Titulo'])!=wanted:
                continue
            day_text, month_text, year_text = row['Data Vencimento'].split('/')
            maturity = date(int(year_text),int(month_text),int(day_text))
            if (selected and maturity!=selected) or (named_year and maturity.year!=int(named_year[1])):
                continue
            matches.add((row['Tipo Titulo'],maturity,positive(row['PU Compra Manha']),
                         positive(row['PU Venda Manha'])))
    if not selected and len({match[1] for match in matches})>1:
        raise ValueError('Há mais de um vencimento para esse título na data. Informe o ano no nome ou preencha o vencimento.')
    if len(matches)!=1:
        return []
    name,maturity,buy,sell=matches.pop()
    return [dict(name=name,expiry=maturity.isoformat(),day=day,purchase=buy,sale=sell,source='Tesouro Transparente')]


def ptax(code, day, window):
    code=code.upper()
    if not re.fullmatch(r'[A-Z]{3}',code):
        raise ValueError('Informe o código da moeda com três letras, como USD ou EUR.')
    query=urlencode({'@moeda':f"'{code}'",'@dataCotacao':f"'{date.fromisoformat(day):%m-%d-%Y}'",'$format':'json'})
    rows=json.loads(download(PTAX_URL+'?'+query,128*1024),parse_float=Decimal)['value']
    values={(positive(row['cotacaoCompra']),positive(row['cotacaoVenda']))
            for row in rows if str(row.get('dataHoraCotacao',''))[:10]==day
            and str(row.get('tipoBoletim','')).casefold() in ('fechamento','fechamento ptax')}
    if len(values)!=1:
        return []
    buy,sell=values.pop()
    return [dict(name=code,day=day,purchase=buy,sale=sell,source='Banco Central · PTAX')]


@lru_cache(maxsize=256)
def _lookup(kind, code, day, expiry, window):
    if not _slots.acquire(blocking=False):
        raise RuntimeError('As consultas de mercado estão ocupadas.')
    try:
        if kind=='fx':
            return ptax(code,day,window)
        if kind=='treasury':
            return treasury(code,expiry,day,window)
        return listed(kind,code,day,window)
    finally:
        _slots.release()


def lookup(filters):
    kind=filters.get('kind')
    allowed={'kind','identifier','day','expiry'} if kind=='treasury' else {'kind','identifier','day'}
    if filters.keys()!=allowed or kind not in LISTED_TYPES | {'fx','treasury'}:
        raise ValueError('Confira o tipo e os dados usados na consulta.')
    code=filters['identifier'].strip()
    if not 1<=len(code)<=80:
        raise ValueError('Informe o código ou o nome do ativo.')
    day=application_day(filters['day'])
    if day>today_in_sao_paulo():
        raise ValueError('Informe uma data de referência até hoje.')
    return {'matches':_lookup(kind,code,day.isoformat(),filters.get('expiry'),int(time())//900)}
