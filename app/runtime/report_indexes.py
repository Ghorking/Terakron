"""Monthly BCB references for comparing closing balances. No workspace data is transmitted."""
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
import json
from urllib.request import urlopen


@lru_cache(maxsize=32)
def monthly_index(series, start, end, cache_hour):
    if series not in (1,433) or not 0 <= (end-start).days <= 366:
        raise ValueError('Confira o período e o índice.')
    url=(f'https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series}/dados?formato=json'
         f'&dataInicial={start:%d/%m/%Y}&dataFinal={end:%d/%m/%Y}')
    with urlopen(url,timeout=7) as source:
        raw=source.read(65537)
    if len(raw)>65536:
        raise ValueError('Série pública excede o limite da consulta.')
    months={}
    for row in json.loads(raw):
        day=datetime.strptime(row['data'],'%d/%m/%Y').date()
        value=Decimal(row['valor'])
        if start<=day<=end and value.is_finite() and (value>0 if series==1 else value>-100):
            k=day.isoformat()[:7]
            if k not in months or months[k]['day']<day.isoformat():
                months[k]=dict(day=day.isoformat(),value=str(value))
    return dict(source=f'BCB · SGS {series}',months=months)
