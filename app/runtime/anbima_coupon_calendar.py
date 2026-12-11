"""Read announced dates from the public SND agenda. Its rates are not cash amounts."""

from datetime import date, timedelta
from functools import lru_cache
from html.parser import HTMLParser
from http.client import HTTPException
import re
from threading import BoundedSemaphore
from time import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from note_market import folded

BASE = 'https://debentures.prd.anbima.com.br/exploreosnd/consultaadados/eventosfinanceiros/'
SOURCE = BASE+'agenda_f.asp'
KINDS = {'JUROS':'interest','AMORTIZACAO':'amortization','RESGATE':'principal','VENCIMENTO':'principal'}
_slots = BoundedSemaphore(1)


class AgendaRows(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag=='tr':
            self.row = []
        if tag=='td' and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag=='td' and self.cell is not None and self.row is not None:
            value = ' '.join(' '.join(self.cell).split())
            if value:
                self.row.append(value)
            self.cell = None
        if tag=='tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = self.cell = None


def br_date(value):
    day,month,year = (int(part) for part in value.split('/'))
    return date(year,month,day)


def parse(text, earliest, latest):
    if 'Tipo de Remunera' not in text and 'Nenhum registro' not in text:
        raise ValueError('Resposta da agenda ANBIMA não reconhecida.')
    parser = AgendaRows()
    parser.feed(text)
    result = set()
    for row in parser.rows:
        if len(row)<5 or not re.fullmatch(r'[A-Z0-9]{6}',row[3]):
            continue
        kind = KINDS.get(folded(row[4]))
        if not kind:
            continue
        try:
            event,payment = br_date(row[0]),br_date(row[1])
        except ValueError:
            continue
        if earliest<=payment<=latest:
            result.add((row[3],payment.isoformat(),kind,event.isoformat()))
    return result


@lru_cache(maxsize=8)
def _fetch(today, window):
    start = today-timedelta(days=30)
    end = today+timedelta(days=90)
    filters = urlencode(dict(emissor='',ativo='',evento='',dt_ini='',dt_fim='',
                            dt_pgto_ini=start.strftime('%d/%m/%Y'),dt_pgto_fim=end.strftime('%d/%m/%Y'))).encode()
    request = Request(BASE+'agenda_r.asp',data=filters,headers={'Referer':SOURCE,'User-Agent':'TeraKron Local'})
    with urlopen(request,timeout=7) as response:
        data = response.read(6_000_001)
        encoding = response.headers.get_content_charset() or 'cp1252'
    if len(data)>6_000_000:
        raise ValueError('Agenda ANBIMA acima do limite.')
    return parse(data.decode(encoding,errors='replace'),start,end)


def schedule(today):
    if not _slots.acquire(blocking=False):
        return set(), True
    try:
        return _fetch(today,int(time())//3600), False
    except (OSError, HTTPException, LookupError, ValueError):
        return set(), True
    finally:
        _slots.release()
