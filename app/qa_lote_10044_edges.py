from pathlib import Path
import sys,sqlite3
from datetime import date
sys.path.insert(0,str(Path(__file__).resolve().parent/'runtime'))
from wealth_history import WealthHistory
from ofx_import import OFXImport
d=sqlite3.connect(':memory:')
d.executescript("CREATE TABLE accounts(id,name,cents,initial_day,active);CREATE TABLE cards(id,account_id);CREATE TABLE movements(account_id,cents,day,deleted);INSERT INTO accounts VALUES(1,'Banco',10000,'2026-01-15',1),(2,'Cartão',-5000,'2026-02-01',0);INSERT INTO movements VALUES(1,-100,'2026-02-01',0),(1,-9999,'2026-02-01',1),(2,100,'2026-02-01',0);")
snapshot=d.total_changes
result=WealthHistory.report(d,'2026-03',today=date(2026,3,17))
assert result['rows'][-3]['cents']==10000
assert result['rows'][-2]['cents']==5000 # inactive debt included; internal transfer neutral
assert result['rows'][-1]['partial'] and result['rows'][-1]['day']=='2026-03-17'
assert all(r['cents'] is None for r in result['rows'][:-3])
assert WealthHistory.report(d,'2026-03','2',today=date(2026,3,17))['rows'][-1]['cents']==-4900
assert snapshot==d.total_changes
d.execute("INSERT INTO accounts VALUES(3,'Saldo desconhecido',0,NULL,1)");d.commit()
assert WealthHistory.report(d,'2026-03',today=date(2026,3,17))['rows'][-1]['cents'] is None
assert WealthHistory.report(d,'2026-03','1',today=date(2026,3,17))['rows'][-1]['cents']==9900
for month,account in [('2026-04',''),('2026-00',''),('2026-03','-1')]:
    try:WealthHistory.report(d,month,account,today=date(2026,3,17))
    except ValueError:pass
    else:raise AssertionError('Filtro inválido aceito')
raw=b'<OFX><STMTRS><CURDEF>BRL<BANKACCTFROM><ACCTID>123</BANKACCTFROM><BANKTRANLIST><STMTTRN><TRNTYPE>XFER<DTPOSTED>20260101<TRNAMT>5.00<FITID>x</STMTTRN></BANKTRANLIST></STMTRS></OFX>'
r=OFXImport.read(raw)[0][1];assert r['tipo']=='transferencia' and r['_ofx_incoming_transfer']
for attack in [raw.replace(b'<STMTTRN>',b'<STMTTRN><STMTTRN>'),raw.replace(b'BRL',b'USD'),raw.replace(b'<OFX>',b'<!ENTITY x SYSTEM "file:///etc/passwd"><OFX>'),raw.replace(b'<STMTTRN>',b'<STMTTRN>'*10000)]:
    try:OFXImport.read(attack)
    except ValueError:pass
    else:raise AssertionError('OFX inválido aceito')
print('APROVADO: corte no dia atual, cobertura, dívida inativa, zeros, exclusões, filtros e leitura sem mutação; OFX não classifica transferência como renda e recusa entidades/aninhamento.')
