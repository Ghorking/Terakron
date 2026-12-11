"""Discover fixed-income cash events and maintain only untouched automatic forecasts."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from http.client import HTTPException
import re
from time import time

from finance_validation import FinanceValidationError
from investment_income_forecasts import positions
from investment_income_treasury import coupons
from investment_issue_estimate import cents, treasury
from investment_payment_reference import AGENDA, EventTable, br_date, download, reference
from investment_private_cash import LABELS, TABLE, compatible, credits_on_day, save, settle, treasury_due
from investment_private_estimate import inputs
from investment_settlement import table_exists
from note_market import folded

TRACK = 'investment_payment_sync'
KINDS = {'JUROS':'interest','PAGAMENTO DE JUROS':'interest','AMORTIZACAO':'amortization','VENCIMENTO':'principal'}
PRIVATE = {'CRI','CRA','Debênture'}


def scheduled(title, today, snd):
    start,end = today-timedelta(days=30),today+timedelta(days=90)
    if title['kind']=='Tesouro Direto':
        due = date.fromisoformat(treasury_due(title))
        dates = {d:'interest' for offset in (0,90) for d,_ in coupons(title,start+timedelta(days=offset-1)) if start<=d<=end and d<due}
        if start<=due<=end:
            dates[due]='principal'
        return [(day,kind,{},reference(title,kind,day,today)) for day,kind in dates.items()]
    code=title.get('code','')
    if title['kind'] not in PRIVATE or not re.fullmatch(r'[A-Z0-9]{5,20}',code):
        return []
    events=defaultdict(dict)
    for ticker,day,kind,_ in snd:
        if code==ticker and kind!='combined':
            events[date.fromisoformat(day)][kind]=None
    try:
        parser=EventTable()
        parser.feed(download(AGENDA+code,int(time())//3600))
        if parser.codes=={code} and parser.rows and parser.rows[0]==['Data','Evento','% do nominal']:
            seen=set()
            for row in parser.rows[1:]:
                if len(row)!=3 or folded(row[1]) not in KINDS:
                    continue
                day=br_date(row[0])
                if not start<=day<=end:
                    continue
                kind=KINDS[folded(row[1])]
                value=None
                if (day,kind) not in seen and re.fullmatch(r'[0-9]{1,3}(?:,[0-9]{1,8})?%',row[2]):
                    rate=Decimal(row[2][:-1].replace(',','.'))
                    if 0<rate<=100:
                        value=rate
                seen.add((day,kind))
                events[day][kind]=value
    except (ValueError,OSError,HTTPException,LookupError):
        pass
    try:
        paid=published(code,start,end)
    except (ValueError,OSError,HTTPException,LookupError):
        paid={}
    for day,reported in paid.items():
        for kind in reported:
            events[day].setdefault(kind,None)
    result=[]
    for day,parts in events.items():
        if not start<=day<=end:
            continue
        kind='principal' if 'principal' in parts else 'combined' if len(parts)>1 else next(iter(parts))
        result.append((day,kind,parts,paid.get(day,{})))
    return result


def prepare(db,titles,today):
    return {asset:title for asset,title in titles.items() if title['kind'] in PRIVATE|{'Tesouro Direto'}
            and any(q>0 for q in positions(db,asset,today.isoformat()).values())}


def amount(db,title,asset,account,day,kind,parts,ref,today):
    data=dict(asset=str(asset),cash_account=str(account),kind=kind,settlement_day=day.isoformat(),
              basis='252',tax_mode='person',accrual_start='',nominal=ref.get('value',''))
    if title['kind']=='Tesouro Direto':
        return treasury(db,title,data,today)['cents']
    # Private applications currently carry principal in BRL. Never multiply a per-security PU by that balance.
    units=reported_units(db,asset,account) if ref else None
    unit_payment=units is not None and parts and all(ref.get(k) is not None for k in parts)
    if not unit_payment and (not parts or any(v is None for v in parts.values()) or kind=='principal'):
        return None
    data['accrual_start']=(day-timedelta(days=1)).isoformat()
    lots=inputs(db,title,data,today,require_residual=not unit_payment)[-1]
    total=0
    basis=sum(p for _,p in lots)
    for entered,principal in lots:
        if unit_payment:
            share=units*principal/basis*100
            interest=share*ref.get('interest',0)
            capital=share*(ref.get('amortization',0)+ref.get('principal',0))
        else:
            interest=Decimal(principal)*parts.get('interest',0)/100
            capital=Decimal(principal)*parts.get('amortization',0)/100
        days=(day-entered).days
        ir=Decimal('22.5') if days<=180 else 20 if days<=360 else Decimal('17.5') if days<=720 else 15
        total+=cents(capital+interest)-(cents(interest*ir/100) if title['kind']=='Debênture' else 0)
    return total


def owned(db,asset,account,day):
    if not table_exists(db,TABLE):
        return []
    return db.execute("""SELECT f.kind,e.id,e.state,e.deleted,e.revision,f.original_entry,e.cents FROM investment_private_cash f
        JOIN lifecycle_entries e ON e.id=f.entry_id WHERE f.asset=? AND f.cash_account=? AND f.payment=?""",(asset,account,day)).fetchall()


def refresh(db,accounts,titles,events,today):
    waiting=[]
    changed=False
    for asset,announcements in events.items():
        title=titles[asset]
        for day,kind,parts,ref in sorted(announcements,key=lambda item:item[0]):
            for account,qty in positions(db,asset,min(day,today).isoformat()).items():
                if qty<=0:
                    continue
                iso=day.isoformat()
                if table_exists(db,'investment_payouts') and db.execute('SELECT 1 FROM investment_payouts p JOIN lifecycle_entries e ON e.id=p.entry_id WHERE p.asset=? AND p.cash_account=? AND p.settlement_day=? AND e.deleted=0',(asset,account,iso)).fetchone():
                    continue
                prior=owned(db,asset,account,iso)
                current=next((r for r in prior if r[0]==kind),None)
                if prior and (not current or current[1]!=current[5] or current[2]!=1 or current[3]):
                    continue
                if not prior and table_exists(db,TRACK):
                    old=db.execute('SELECT f.payment FROM investment_private_cash f JOIN investment_payment_sync s ON s.entry=f.original_entry JOIN lifecycle_entries e ON e.id=f.entry_id WHERE f.asset=? AND f.cash_account=? AND f.kind=? AND f.payment>=? AND e.state=1 AND e.deleted=0',(asset,account,kind,today.isoformat())).fetchall()
                    if any(d not in {a[0].isoformat() for a in announcements} for d, in old):
                        continue
                if not prior and day<today:
                    continue
                if current:
                    stamp=db.execute('SELECT revision,official FROM investment_payment_sync WHERE entry=?',(current[1],)).fetchone() if table_exists(db,TRACK) else None
                    if not stamp or stamp[0]!=current[4]:
                        continue
                if day<=today:
                    candidates=credits_on_day(db,account,iso)
                    identified=[r for r in candidates if title.get('code') and folded(title['code']) in folded(r[1]).split() and compatible(title,kind,r[1])]
                    if identified:
                        unique_asset = sum(t.get('code')==title.get('code') for t in titles.values())==1
                        if current and unique_asset and len(identified)==1 and len(candidates)<=50 and len(prior)==1:
                            settle(db,accounts,current[1],current[4],identified[0][0])
                            changed=True
                        continue
                try:
                    value=amount(db,title,asset,account,day,kind,parts,ref,today)
                except FinanceValidationError:
                    value=None
                if not value or not 0<value<=99_999_999_999:
                    if not current:
                        name=db.execute('SELECT name FROM accounts WHERE id=? AND active=1',(account,)).fetchone()
                        if name:
                            waiting.append(dict(asset=asset,name=title['name'],cash_account=account,account_name=name[0],
                                label='Cupom do Tesouro' if title['kind']=='Tesouro Direto' and kind=='interest' else LABELS[kind],
                                payment=iso,cents=None,dates=[],status='Aguardando valor do evento'))
                    continue
                official = int(bool(ref) and (not ref.get("indicative",True) if title["kind"]=="Tesouro Direto" else bool(parts) and all(ref.get(k) is not None for k in parts) and reported_units(db,asset,account) is not None))
                if current:
                    if stamp[1] and not official:
                        continue
                    if official and not stamp[1]:
                        db.execute("UPDATE investment_payment_sync SET official=1 WHERE entry=?",(current[1],))
                    if value!=current[6]:
                        db.execute('UPDATE lifecycle_entries SET cents=?,revision=revision+1 WHERE id=? AND revision=?',(value,current[1],current[4]))
                        db.execute('UPDATE investment_private_cash SET cents=? WHERE original_entry=?',(value,current[1]))
                        db.execute('UPDATE investment_payment_sync SET revision=? WHERE entry=?',(current[4]+1,current[1]))
                        changed=True
                else:
                    result=save(db,accounts,(asset,account,kind,iso,value),title,today,automatic=True)
                    if result.get('created') and result['state']=='planned':
                        db.execute('CREATE TABLE IF NOT EXISTS investment_payment_sync(entry INTEGER PRIMARY KEY REFERENCES lifecycle_entries(id), revision INTEGER NOT NULL,official INTEGER NOT NULL)')
                        db.execute('INSERT INTO investment_payment_sync SELECT id,revision,? FROM lifecycle_entries WHERE id=?',(official,result['entry_id']))
                        changed=True
    return waiting,changed

def reported_units(db,asset,account,quantity=None):
    from investment_records import decimal
    from account_dates import today_in_sao_paulo
    today=today_in_sao_paulo().isoformat()
    holding=positions(db,asset,today).get(account,0)
    if quantity is not None:
        units=Decimal(decimal(quantity,'Quantidade de títulos',field='quantity'))
        if units<=0 or holding<=0:
            raise FinanceValidationError('Confira a quantidade e a conta da posição.')
        db.execute("""CREATE TABLE IF NOT EXISTS investment_payment_units(
            asset INTEGER,account INTEGER,holding TEXT NOT NULL,units TEXT NOT NULL,
            PRIMARY KEY(asset,account))""")
        db.execute('INSERT OR REPLACE INTO investment_payment_units VALUES(?,?,?,?)',(asset,account,str(holding),str(units)))
    if table_exists(db,'investment_payment_units'):
        row=db.execute('SELECT holding,units FROM investment_payment_units WHERE asset=? AND account=?',(asset,account)).fetchone()
        if row and Decimal(row[0])==holding:
            return Decimal(row[1])
    return None


def published(code,start,end):
    from anbima_coupon_calendar import AgendaRows
    url='https://fixdatabrasil.com.br/asset/'+code.lower()+'/'
    html=download(url,int(time())//3600)
    if f'rel="canonical" href="{url}"' not in html:
        return {}
    values=defaultdict(dict)
    for raw in re.findall(r'<table\b[^>]*>.*?</table>',html,re.I|re.S):
        headers=[folded(re.sub('<[^>]*>','',h)) for h in re.findall(r'<th\b[^>]*>(.*?)</th>',raw,re.I|re.S)]
        if 'VALOR PAGO R' not in headers or 'STATUS' not in headers or 'FONTE' not in headers:
            continue
        parser=AgendaRows()
        parser.feed(raw)
        for row in parser.rows:
            if len(row)!=len(headers):
                continue
            fields=dict(zip(headers,row))
            if folded(fields['FONTE']) not in {'ANBIMA OFICIAL','B3 OFICIAL'}:
                continue
            kind=KINDS.get(folded(fields.get('EVENTO',fields.get('TIPO DE EVENTO',''))))
            day=br_date(fields.get('DATA',fields.get('DATA DO EVENTO','')))
            if not kind or not start<=day<=end:
                continue
            if folded(fields['STATUS']) not in {'LIQUIDADO','PAGO','CONFIRMADO'}:
                if kind not in values[day]:
                    values[day][kind]=None
                continue
            raw_value=fields['VALOR PAGO R'].replace('R$','').strip()
            if kind and start<=day<=end and re.fullmatch(r'(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d{1,12})?',raw_value):
                unit=Decimal(raw_value.replace('.','').replace(',','.'))
                if unit>0:
                    values[day][kind]=unit if kind not in values[day] else None
    return values
