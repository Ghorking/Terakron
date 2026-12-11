"""Public references for treasury face values and scheduled principal repayments."""
from datetime import timedelta
from decimal import Decimal
from functools import lru_cache
from html.parser import HTMLParser
from http.client import HTTPException
import re
from threading import BoundedSemaphore
from time import time
from urllib.request import Request, urlopen

from anbima_coupon_calendar import AgendaRows, br_date
from note_market import folded

VNA = 'https://www.anbima.com.br/informacoes/vna/vna.asp'
AGENDA = 'https://www.valr.com.br/fixed-income/calculator/?asset='
_slots = BoundedSemaphore(4)


@lru_cache(maxsize=64)
def download(url, hour, query_day=None):
    body = ('Data='+query_day.strftime('%d%m%Y')).encode() if query_day else None
    with urlopen(Request(url, data=body, headers={'User-Agent':'TeraKron Local'}), timeout=5) as response:
        data = response.read(400001)
        if len(data)>400000:
            raise ValueError('Página acima do limite.')
        return data.decode(response.headers.get_content_charset() or ('cp1252' if url==VNA else 'utf-8'))


def treasury_family(title):
    name = folded(title)
    for pattern, family in ((r'(?:TESOURO SELIC|LFT)', 'LFT'),
                            (r'(?:TESOURO IPCA(?: COM JUROS SEMESTRAIS)?|NTN B(?: PRINCIPAL)?)','NTN-B'),
                            (r'(?:TESOURO IGP M COM JUROS SEMESTRAIS|NTN C)','NTN-C')):
        if re.fullmatch(pattern+r'(?: [0-9]{4})?', name):
            return family
    return None


def nominal_reference(html, family, day, today):
    rows = AgendaRows()
    rows.feed(html)
    code = {'LFT':'210100','NTN-B':'760199','NTN-C':'770100'}[family]
    found = set()
    section = None
    date_ref = None
    for row in rows.rows:
        if row in (['NTN-B'],['NTN-C'],['LFT']):
            section,date_ref = row[0],None
        elif section==family:
            if len(row)==2 and folded(row[0])=='CODIGO SELIC':
                date_ref = br_date(row[1])
            elif len(row)>=2 and row[0]==code and date_ref and re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{1,8}',row[1]):
                value = Decimal(row[1].replace('.','').replace(',','.'))
                if value>0 and (date_ref==day or day>today and today-timedelta(days=7)<=date_ref<=today):
                    found.add((date_ref,format(value,'f')))
    if len(found)==1:
        stamp,value = found.pop()
        return dict(value=value,reference_day=stamp.isoformat(),source='ANBIMA',url=VNA,indicative=stamp!=day)


class EventTable(HTMLParser):
    def __init__(self):
        super().__init__()
        self.codes = set()
        self.in_agenda = 0
        self.table = False
        self.row = None
        self.cell = None
        self.rows = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag=='input' and attrs.get('name')=='asset_codigo_b3':
            self.codes.add(attrs.get('value'))
        if tag=='div' and (self.in_agenda or attrs.get('id')=='agenda-block'):
            self.in_agenda += 1
        if self.in_agenda:
            if tag=='table':
                self.table = True
            elif self.table and tag=='tr':
                self.row = []
            elif self.row is not None and tag in ('td','th'):
                self.cell = []

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)

    def handle_endtag(self, tag):
        if tag in ('td','th') and self.cell is not None:
            self.row.append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif tag=='tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag=='table':
            self.table = False
        elif tag=='div' and self.in_agenda:
            self.in_agenda -= 1


def amort_reference(html, code, day):
    table = EventTable()
    table.feed(html)
    if table.codes!={code} or not table.rows or table.rows[0]!=['Data','Evento','% do nominal']:
        return
    results = [row[2] for row in table.rows[1:] if len(row)==3 and row[0]==day.strftime('%d/%m/%Y')
               and folded(row[1])=='AMORTIZACAO']
    if len(results)==1 and re.fullmatch(r'\d{1,3}(?:,\d{1,8})?%',results[0]):
        value = Decimal(results[0][:-1].replace(',','.'))
        if 0<value<=100:
            return dict(value=format(value,'f'),reference_day=day.isoformat(),source='Valr · agenda ANBIMA',url=AGENDA+code,indicative=False)


def reference(title, kind, day, today):
    if not _slots.acquire(blocking=False):
        return {}
    try:
        hour = int(time())//3600
        if title['kind']=='Tesouro Direto':
            family = treasury_family(title.get('title',''))
            if family:
                return nominal_reference(download(VNA,hour,day if day<today else None),family,day,today) or {}
        code=title.get('code','')
        if title['kind'] in {'CRI','CRA','Debênture'} and kind in {'combined','amortization'} and re.fullmatch(r'[A-Z0-9]{5,20}',code):
            return amort_reference(download(AGENDA+code,hour),code,day) or {}
    except (OSError, HTTPException, ValueError, LookupError):
        pass
    finally:
        _slots.release()
    return {}
