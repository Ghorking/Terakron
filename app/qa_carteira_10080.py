from datetime import date
import sqlite3,json
from investment_valuation import monthly_valuation
from investment_records import ensure
from investment_notes import note_history
db=sqlite3.connect(':memory:')
db.execute('create table accounts(id integer,name text)');db.executemany('insert into accounts values(?,?)',[(1,'A'),(2,'B')]);ensure(db)
db.execute("insert into investment_assets values(1,'EXEM3','Ação',1,1)")
db.execute("insert into investment_quotes values(1,'2026-10-01','12','QA')")
db.execute("create table investment_notes(id integer,account_id integer,number text,broker text,trading_day text,net_cents integer, fees_cents integer, settlement_day text,trades_json text)")
def trade(i,a,d,q,side):
 t=dict(security='EXEM3',market='vista',side=side,quantity=q,gross_cents=q*1000,fee_cents=q)
 db.execute('insert into investment_notes values(?,?,?,?,?,?,?,?,?)',(i,a,str(i),'QA',d,q*(999 if side=='V' else -1001),q,d,json.dumps([t])))
def at(m,acct=None):
 return monthly_valuation(db,date(2026,12,3),start_month=m,end_month=m,account_id=acct)
trade(1,1,'2026-10-01',10,'C');trade(2,2,'2026-10-01',2,'C');trade(3,1,'2026-11-03',4,'V')
assert len(note_history(db,search='EXEM3')['rows'])==3
# 11/12/2026: histórico mostra a data da liquidação e filtra por ela.
rows=note_history(db)['rows'];assert {r['settlement_day'] for r in rows}=={'2026-10-01','2026-11-03'}
assert [r['id'] for r in note_history(db,settlement_query='03/11')['rows']]==[3]
r=at('2026-11',1);h=r['points'][0]['holdings'][0];assert h['cost_cents']==6006 and h['cents']==7200 and r['activity']==dict(count=1,net=3996,fees=4)
assert at('2026-10')['points'][0]['cents']==14400
db.execute("insert into investment_positions values(1,1,'2026-10-31','14')")
assert at('2026-11',1)['points'][0]['holdings'][0]==dict(asset=1,account=1,quantity='10',cost_cents=None,cents=12000)
db.execute('delete from investment_quotes')
assert at('2026-11',2)['points'][0]['cents'] is None
print('OK notas, busca do papel, custo, venda, filtro por conta e data, posição informada e cobertura.')
