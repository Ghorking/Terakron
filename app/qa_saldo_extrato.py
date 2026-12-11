import sqlite3
import time
from beta_runtime import BetaQueries

db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE accounts(id INTEGER PRIMARY KEY, cents INTEGER, initial_day TEXT);
CREATE TABLE cards(account_id INTEGER);
CREATE TABLE movements(id INTEGER PRIMARY KEY, account_id INTEGER, day TEXT, cents INTEGER, deleted INTEGER);
INSERT INTO accounts VALUES(1,10000,'2026-01-01'),(2,2500,'2026-01-10'),(3,99999,'2026-01-01');
INSERT INTO cards VALUES(3);
INSERT INTO movements VALUES(1,1,'2026-01-03',-987,0),(2,1,'2026-01-11',-500,0),
    (3,2,'2026-01-11',500,0),(4,1,'2026-01-12',100,1),(5,3,'2026-01-15',100,0);
''')
run = BetaQueries._running_balances
combined = run(db, '2026-01-01', '2026-02-01', None, 0, [1,2,3])
assert combined == {1:9013, 2:11013, 3:11513}, combined
assert run(db, '2026-01-01', '2026-02-01', 1, 0, [1,2]) == {1:9013, 2:8513}
assert run(db, '2026-01-01', '2026-02-01', None, None, [1]) == {}
assert run(db, '2026-01-01', '2026-02-01', None, 0, [3]) == {3:11513}
db.executemany('INSERT INTO movements VALUES(?,?,?,?,?)',
               ((n, 1, '2026-01-20', 1, 0) for n in range(100, 10100)))
started = time.perf_counter()
limited = run(db, '2026-01-01', '2026-02-01', 1, 0, [10099])
elapsed = (time.perf_counter() - started) * 1000
assert limited == {10099:18513}, limited
print(f'APROVADO: 10000 movimentos no mês; retorno limitado a 1 linha em {elapsed:.1f} ms.')
print('APROVADO: saldo realizado respeita aberturas, exclusão, transferência e conta filtrada.')
