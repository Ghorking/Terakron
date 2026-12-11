"""Verifica os recursos compartilhados e as referências usadas para valorar os ativos."""
from datetime import date
from gzip import decompress
from io import BytesIO
import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from beta_pages import BetaPages
from b3_closing_quotes import parse_closing_prices
from homologacao_layout_notas import ROUTE, apply_shared_pages, attach
from homologacao_paginas_notas import LOCAL_REVISION
from option_expirations import expiring_options
from report_indexes import monthly_index


def market_row(symbol, market, price, trades):
    row = bytearray(b' ' * 245)
    row[:10] = b'0120261104'
    row[12:24] = symbol.ljust(12).encode('ascii')
    row[24:27] = market.encode('ascii')
    row[52:56] = b'R$  '
    row[108:121] = f'{price:013d}'.encode('ascii')
    row[147:152] = f'{trades:05d}'.encode('ascii')
    row[188:201] = b'0000000004400'  # Preço de exercício distinto do prêmio
    row[210:217] = b'0000001'
    row[230:242] = b'BR1234567890'
    return bytes(row) + b'\r\n'


buf = BytesIO()
with ZipFile(buf, 'w') as archive:
    archive.writestr('historico.txt', b''.join([
        market_row('CALLQA', '070', 125, 1), market_row('PUTQA', '080', 371, 2),
        market_row('SEMNEG', '070', 999, 0), market_row('ACAOQA', '010', 5000, 1)]))
assert parse_closing_prices(buf.getvalue(), '2026-11-04', options=True) == {
    ('CALLQA','BR1234567890'):'1.25', ('PUTQA','BR1234567890'):'3.71'}
assert parse_closing_prices(buf.getvalue(), '2026-11-04') == {('ACAOQA','BR1234567890'):'50'}

rows = [{'data':d,'valor':v} for d,v in [('29/10/2026','5.21'),('01/09/2026','5.18'),
                                          ('10/10/2026','4.99'),('30/10/2026','0')]]
with patch('report_indexes.urlopen', return_value=BytesIO(json.dumps(rows).encode())):
    rates = monthly_index(1, date(2026,9,1), date(2026,11,30), 1)['months']
assert rates == {'2026-10':{'day':'2026-10-29','value':'5.21'},
                 '2026-09':{'day':'2026-09-01','value':'5.18'}}


def option(ticker, expiry, side, quantity):
    return {'instrument':{'ticker':ticker,'expiration_day':expiry,'category':'Opção','option_type':'compra'},
            'market':'opcao de compra','side':side,'quantity':quantity}


with sqlite3.connect(':memory:') as db:
    db.executescript("""CREATE TABLE accounts(id INTEGER, name TEXT);
        INSERT INTO accounts VALUES(1,'Corretora A'),(2,'Corretora B');
        CREATE TABLE investment_notes(id INTEGER, account_id INTEGER, trading_day TEXT, trades_json TEXT);
        CREATE TABLE investment_note_corrections(note_id INTEGER,action TEXT);
        INSERT INTO investment_note_corrections VALUES(3,'reverse');""")
    db.executemany("INSERT INTO investment_notes VALUES(?,?,?,?)", [
        (1,1,'2026-11-11',json.dumps([option('PETRK31','2026-11-13','C',12),
              option('PETRK31','2026-11-13','V',2),option('VALEK241','2026-11-12','V',20),
              option('VALEK93','2026-11-13','C',5),option('VALEK93','2026-11-13','V',5)])),
        (2,2,'2026-11-11',json.dumps([option('PETRK31','2026-11-13','V',50)])),
        (3,1,'2026-11-12',json.dumps([option('PETRK31','2026-11-13','C',100)])),
        (4,1,'2026-11-13',json.dumps([option('PETRK31','2026-11-13','V',50)])),
    ])
    assert [(r['ticker'],r['quantity'],r['status']) for r in expiring_options(db,date(2026,11,12),1)] == [
        ('VALEK241',-20,'hoje'),('PETRK31',10,'amanhã')]
    assert [r['quantity'] for r in expiring_options(db,date(2026,11,12),2)] == [-50]
    assert expiring_options(db,date(2026,11,14)) == []
with sqlite3.connect(':memory:') as other_workspace:
    assert expiring_options(other_workspace,date(2026,11,12)) == []

app = BetaPages(SimpleNamespace(identity=None), 'qa.test', investments_enabled=True)
apply_shared_pages(app)
home = app.assets['/'][1]
assert b'financial-reports.js' in home and b'investment-note-home' in home
assert b'notas-layouts' not in home and ROUTE+'-barra.css' not in app.assets
assert decompress(app.compressed_css) == app.assets['/beta.css'][1]
apply_shared_pages(app)
assert home == app.assets['/'][1]
dispatch = attach(app)
local = app.assets['/'][1].decode('utf-8')
assert local.count('data-note-layout=') == 7 and 'versão '+app.api.release_version+' '+LOCAL_REVISION in local
for method, expected in [('GET','200'),('HEAD','200'),('POST','405')]:
    responses = []
    body = dispatch({'PATH_INFO':ROUTE, 'REQUEST_METHOD':method}, lambda status,headers:responses.append(status))
    assert responses[0].startswith(expected) and bool(body[0]) == (method=='GET')
print('APROVADO: prêmio do pregão, câmbio mensal, páginas compartilhadas e sete controles exclusivos da homologação local.')
