"""Discover published cash payouts and identify credits already in the workspace."""

from calendar import monthrange
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import re
from threading import BoundedSemaphore
from time import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import BadZipFile

from b3_closing_quotes import bundled_prices
from investment_records import validate_isin
from investment_settlement import table_exists
from note_market import daily, folded


_slots = BoundedSemaphore(2)
BDI_HOST = 'https://arquivos.b3.com.br'
_TABLE = 'CREDITO DE PROVENTOS'
_REPORT = re.compile(
    r'(?<![A-Z0-9])(?P<isin>BR(?:[A-Z0-9] ?){9}[0-9]) +[0-9]{2,7} +'
    r'(?P<kind>DIVIDENDOS?|JUROS SOBRE (?:O )?CAPITAL PR[ÓO]PRIO|JRS CAP PROPRIO|RENDIMENTOS?|JUROS) +'
    r'(?P<approved>-|\d{2}/\d{2}/\d{4}) +(?P<value>[0-9.]+,[0-9]{1,12}) +'
    r'(?P<payment>\d{2}/\d{2}/\d{4})\s*$',re.I)
_CUES = (
    ('jcp',re.compile(r'\b(?:JCP|JSCP|JUROS SOBRE (?:O )?CAPITAL(?: PROPRIO)?|JRS CAP PROPRIO)\b')),
    ('dividend',re.compile(r'\b(?:DIVIDENDOS?|DIV)\b')),
    ('yield',re.compile(r'\b(?:RENDIMENTOS?|REND|CUPOM|CUPONS|JUROS(?! DE MORA))\b')),
)


def month_bounds(month, today):
    start=date.fromisoformat(month+'-01')
    if start>today or not 2000<=start.year:
        raise ValueError('Confira o mês da consulta.')
    return start,min(today,start.replace(day=monthrange(start.year,start.month)[1]))


def bdi_url(day):
    return f"{BDI_HOST}/bdi/download/bdi/{day}/BDI_04-1_{day.replace('-','')}.pdf"


def parse_bdi_pages(pages, day):
    """Read the cash-credit table only. Dates and currency values are verified by row."""
    seen=False
    inside=False
    rows={}
    for page in pages:
        for raw in page.splitlines():
            line=raw.strip()
            if not line:
                continue
            heading=folded(line) if len(line)<65 else ''
            if heading==_TABLE:
                inside=seen=True
            elif heading in ('CUSTODIA FUNGIVEL','EVENTOS CORPORATIVOS','PROVENTOS A APROPRIAR'):
                inside=False
            if not inside:
                continue
            match=_REPORT.search(line)
            if not match:
                continue
            value=match.groupdict()
            isin=value['isin'].replace(' ','').upper()
            try:
                validate_isin(isin)
                payment=datetime.strptime(value['payment'],'%d/%m/%Y').date().isoformat()
                approved=None if value['approved']=='-' else datetime.strptime(value['approved'],'%d/%m/%Y').date().isoformat()
            except ValueError:
                continue
            if payment!=day or (approved and approved>payment):
                continue
            raw_kind=folded(value['kind'])
            kind='dividend' if raw_kind.startswith('DIVIDENDO') else 'jcp' if 'CAPITAL' in raw_kind or 'CAP PROPRIO' in raw_kind else 'yield'
            unit=Decimal(value['value'].replace('.','').replace(',','.')).normalize()
            if unit<=0:
                continue
            amount=format(unit,'f')
            identity=isin,kind,payment,approved or '',amount
            fingerprint=sha256('|'.join(identity).encode()).hexdigest()[:16]
            rows[identity]=dict(isin=isin,payout_type=kind,payment=payment,event_day=approved,unit=amount,
                                receipt=f'BDI-{payment}-{fingerprint}',source=bdi_url(day))
    return list(rows.values()) if seen else None


@lru_cache(maxsize=160)
def bulletin(day, refresh_window):
    from pypdf import PdfReader
    try:
        with urlopen(Request(bdi_url(day),headers={'User-Agent':'TeraKron'}),timeout=4) as response:
            data=response.read(2_000_001)
    except HTTPError as error:
        if error.code in (403,404,410):
            return None
        raise
    if not data.startswith(b'%PDF') or len(data)>2_000_000:
        return None
    pdf=PdfReader(BytesIO(data))
    if len(pdf.pages)>16:
        return None
    return parse_bdi_pages((p.extract_text(extraction_mode='layout') or '' for p in pdf.pages),day)


def context(db, month, today, account):
    from investment_review import review
    first,last=month_bounds(month,today)
    view=review(db,'proventos',month,account,today)
    assets={}
    if table_exists(db,'investment_assets'):
        for identity,name,kind in db.execute('''SELECT id,name,kind FROM investment_assets
            ORDER BY active DESC,id DESC LIMIT 1000'''):
            assets[identity]=dict(id=identity,name=name,kind=kind)
    if assets and table_exists(db,'investment_asset_identifiers'):
        for asset,field,value in db.execute('SELECT asset,field,value FROM investment_asset_identifiers'):
            if asset in assets:
                assets[asset][field]=value
    if assets and table_exists(db,'investment_fixed_titles'):
        for asset,code,cnpj,issuer,title in db.execute('''SELECT asset,json_extract(terms,'$.code'),json_extract(terms,'$.cnpj'),
                                             json_extract(terms,'$.issuer'),json_extract(terms,'$.title')
                                             FROM investment_fixed_titles'''):
            if asset in assets:
                if code:
                    assets[asset]['code']=code
                if cnpj:
                    assets[asset]['cnpj']=cnpj
                if issuer:
                    assets[asset]['issuer']=issuer
                if title:
                    assets[asset]['title']=title
    registered={}
    if table_exists(db,'investment_payouts'):
        active_account='AND cash_account=?' if account else ''
        args=(first.isoformat(),last.isoformat(),account) if account else (first.isoformat(),last.isoformat())
        for asset,kind,payment,receipt in db.execute('''SELECT asset,payout_type,settlement_day,receipt
            FROM investment_payouts WHERE settlement_day BETWEEN ? AND ? '''+active_account,args):
            registered.setdefault((asset,kind,payment),set()).add(receipt)
    return first,last,assets,view['credits'],registered


def market_identifiers(assets, last):
    result=defaultdict(list)
    missing=defaultdict(list)
    for asset in assets.values():
        if asset.get('isin'):
            result[asset['isin']].append(asset)
        elif asset.get('ticker') and not asset['ticker'].endswith('.'):
            missing[asset['ticker']].append(asset)
    if not missing:
        return {isin:values for isin,values in result.items() if len(values)==1}
    evidence=defaultdict(set)
    catalog=bundled_prices()
    oldest=(last-timedelta(days=62)).isoformat()
    for day in sorted((day for day in catalog if oldest<=day<=last.isoformat()),reverse=True)[:30]:
        for ticker,isin in catalog[day]:
            if ticker in missing:
                evidence[ticker].add(isin)
    if missing.keys()-evidence.keys():
        for offset in range(4):
            market_day=last-timedelta(days=offset)
            if market_day.weekday()>=5:
                continue
            try:
                identifiers=daily(market_day.isoformat())
            except (OSError,ValueError,TimeoutError,BadZipFile):
                continue
            for ticker in missing.keys()-evidence.keys():
                if ticker in identifiers:
                    evidence[ticker].add(identifiers[ticker][2])
            break
    for ticker,matches in evidence.items():
        if len(matches)==1:
            result[next(iter(matches))].extend(missing[ticker])
    # A duplicated cadastro needs a user decision rather than two suggestions.
    return {isin:values for isin,values in result.items() if len(values)==1}


def bank_matches(assets, credits):
    identifiers=defaultdict(set)
    names=defaultdict(set)
    issuers={}
    for asset in assets.values():
        for field in ('ticker','isin','cnpj','code'):
            code=folded(asset.get(field) or '').replace(' ','')
            if len(code)>=3:
                identifiers[code].add(asset['id'])
        for field in ('name','title'):
            name=folded(asset.get(field) or '')
            if len(name)>=8:
                names[asset['id']].add(name)
        issuer=folded(asset.get('issuer') or '')
        if len(issuer)>=6:
            issuers[asset['id']]=(folded(asset['kind']),issuer)
    result=defaultdict(list)
    for credit in credits:
        words=folded(credit['memo'])
        kind=next((kind for kind,pattern in _CUES if pattern.search(words)),None)
        if not kind:
            continue
        tokens=set(words.split())
        tokens.update(re.findall(r'(?<!\d)\d{14}(?!\d)',re.sub(
            r'(?<!\d)\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}(?!\d)',
            lambda match:re.sub(r'\D','',match[0]),credit['memo'])))
        found=set().union(*(identifiers[token] for token in tokens if token in identifiers))
        if not found:
            text=f' {words} '
            found={asset for asset,items in names.items() if any(f' {name} ' in text for name in items)}
            found.update(asset for asset,(kind,issuer) in issuers.items() if f' {kind} ' in text and f' {issuer} ' in text)
        if len(found)!=1:
            continue
        asset=next(iter(found))
        result[(asset,kind,credit['day'])].append(dict(
            asset=asset,asset_name=assets[asset]['name'],asset_class=assets[asset]['kind'],
            payout_type=kind,payment=credit['day'],event_day=None,receipt=f"EXTRATO-{credit['movement']}",
            credit=credit))
    return result


def find(snapshot):
    first,last,assets,credits,registered=snapshot
    bank=bank_matches(assets,credits)
    has_market_ids=any(asset.get('isin') or asset.get('ticker') for asset in assets.values())
    sources={}
    weekdays=[day.isoformat() for offset in range((last-first).days+1)
              if (day:=first+timedelta(days=offset)).weekday()<5] if has_market_ids else []
    scanned=0
    busy=False
    window=int(time())//3600
    if weekdays:
        if not _slots.acquire(blocking=False):
            busy=True
        else:
            try:
                from pypdf.errors import PdfReadError
                def query(day):
                    try:
                        return bulletin(day,window if day==last.isoformat() else first.toordinal()//7)
                    except (OSError,ValueError,TimeoutError,PdfReadError):
                        return None
                instruments=market_identifiers(assets,last)
                if instruments:
                    with ThreadPoolExecutor(max_workers=4) as workers:
                        for published in workers.map(query,weekdays):
                            if published is None:
                                continue
                            scanned+=1
                            for event in published:
                                for asset in instruments.get(event['isin'],[]):
                                    key=(asset['id'],event['payout_type'],event['payment'])
                                    sources.setdefault(key,[]).append(dict(event,asset=asset['id'],asset_name=asset['name'],
                                                                           asset_class=asset['kind']))
            finally:
                _slots.release()
    matches=[]
    for key in sources.keys()|bank.keys():
        official=sources.get(key,[])
        local=bank.get(key,[])
        prior=registered.get(key,set())
        if prior and (len(official)==1 or any(not ref.startswith('BDI-') for ref in prior)):
            official=[]
        if len(official)==len(local)==1:
            local_credit=local[0]
            official=[dict(official[0],credit=local_credit['credit'])]
            local=[]
        matches.extend(item for item in [*official,*local] if item['receipt'] not in prior)
    matches.sort(key=lambda item:(item['payment'],item['asset_name'],item['payout_type'],item['receipt']),reverse=True)
    return dict(suggestions=matches[:100],remaining=max(0,len(matches)-100),scanned=scanned,
                requested=len(weekdays),busy=busy)
