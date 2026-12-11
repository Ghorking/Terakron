import sqlite3
from beta_runtime import BetaQueries
from account_http import AccountReadApp

def fixture():
 d=sqlite3.connect(':memory:')
 d.executescript("""
 CREATE TABLE accounts(id INTEGER,initial_day TEXT,cents INTEGER);
 CREATE TABLE cards(account_id INTEGER);
 CREATE TABLE movements(day TEXT,cents INTEGER,deleted INTEGER,account_id INTEGER);
 CREATE TABLE lifecycle_entries(id INTEGER,expected_day TEXT,kind TEXT,cents INTEGER,account_id INTEGER,destination_id INTEGER,state INTEGER,realized_day TEXT,deleted INTEGER);
 CREATE TABLE lifecycle_occurrences(entry_id INTEGER);
 INSERT INTO accounts VALUES(1,'2026-11-01',10000),(2,'2026-11-01',2000);
 INSERT INTO movements VALUES('2026-11-02',-1000,0,1);
 INSERT INTO lifecycle_entries VALUES(1,'2026-11-03','expense',2000,1,NULL,1,NULL,0);
 INSERT INTO lifecycle_entries VALUES(2,'2026-11-05','transfer',300,1,2,1,NULL,0);
 INSERT INTO lifecycle_entries VALUES(3,'2026-11-06','expense',999,1,NULL,1,'2026-11-06',0);
 """)
 return d
p=dict(start='2026-11-01',end='2026-12-01',account_id=1)
d=fixture();rec=[dict(day='2026-11-04',cents=-500)]
a=BetaQueries._projected_days(d,p,0,rec)
assert a['2026-11-03']==7000 and a['2026-11-04']==6500 and a['2026-11-05']==6200,a
consolidated=BetaQueries._projected_days(d,dict(p,account_id=None),0,rec)
assert consolidated['2026-11-05']==8500,consolidated
assert BetaQueries._projected_days(d,dict(p,account_id=2),0,[])['2026-11-05']==2300
assert BetaQueries._projected_days(d,p,None,rec)=={}
for i in range(250):d.execute("INSERT INTO lifecycle_entries VALUES(?,'2026-11-07','expense',1,1,NULL,1,NULL,0)",(10+i,))
assert BetaQueries._projected_days(d,p,0,rec)['2026-11-07']==5950
assert AccountReadApp.statement_filters('include_planned=1&order=asc&account_id=1&category=2')['include_planned'] is True
try:AccountReadApp.statement_filters('include_planned=banana')
except ValueError:pass
else:raise AssertionError('Filtro inválido aceito')
print('APROVADO: fluxo previsto por conta/consolidado, transferência neutralizada, realizado não duplicado, recorrência, saldo desconhecido e250previsões; filtroHTTP validado.')
