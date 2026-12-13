"""Local regression for filtered card forecasts without accessing a workspace."""
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from beta_runtime import BetaQueries
from card_payments import CardPayments
from app import Accounts

with sqlite3.connect(':memory:') as db:
    db.executescript("""
        CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE cards(id INTEGER PRIMARY KEY, account_id INTEGER, payment_account_id INTEGER);
        CREATE TABLE card_payment_account_opt_out(card_id INTEGER PRIMARY KEY);
        CREATE TABLE card_payment_plans(card_id INTEGER, source_id INTEGER, day TEXT, payment_id INTEGER, superseded INTEGER DEFAULT 0);
        INSERT INTO accounts VALUES (1,'Conta selecionada'),(2,'Outra conta'),(3,'Principal'),
            (4,'Alternativo'),(5,'Descartado'),(6,'Pago'),(7,'Fora do período');
        INSERT INTO cards VALUES (11,3,1),(12,4,2),(13,5,2),(14,6,2),(15,7,2);
        INSERT INTO card_payment_plans(card_id,source_id,day,payment_id) VALUES (12,1,'2026-08-16',NULL),
            (14,1,'2026-08-16',99),(15,1,'2026-09-01',NULL);
        INSERT INTO card_payment_plans VALUES(13,1,'2026-08-16',NULL,1);
    """)
    def forecast(_db, card, _start, _end, default_source):
        yield '2026-08-17', default_source, 1000, False, '2026-08-17'
        if card == 12:
            yield '2026-08-16', 1, 2000, True, '2026-08-20'
    period = ('2026-08-01', '2026-09-01')
    with patch.object(CardPayments, 'forecast_parts', side_effect=forecast) as calls:
        complete = BetaQueries._invoice_forecasts(db, *period, None)
        assert calls.call_count == 5
        calls.reset_mock()
        limited = BetaQueries._invoice_forecasts(db, *period, 1)
        assert limited == [row for row in complete if row['account_id'] == 1]
        assert [call.args[1] for call in calls.call_args_list] == [11, 12]
    assert {row['cents'] for row in limited} == {-1000, -2000}
print('OK: extrato por conta preserva valor, vencimento e plano alternativo e avalia apenas os cartões relevantes.')

with sqlite3.connect(':memory:') as db:
    db.executescript("""
        CREATE TABLE cards(id INTEGER PRIMARY KEY, account_id INTEGER UNIQUE);
        CREATE TABLE transfers(id INTEGER PRIMARY KEY, source_id INTEGER, destination_id INTEGER);
        INSERT INTO cards VALUES (9,2);
        INSERT INTO transfers VALUES (1,1,2);
        INSERT INTO transfers VALUES (2,3,1);
        WITH RECURSIVE ids(n) AS (SELECT 3 UNION ALL SELECT n+1 FROM ids WHERE n<20000)
            INSERT INTO transfers SELECT n,3,1 FROM ids;
    """)
    class Connection:
        def connect(self):
            return db

    rows=[{'account_id':1,'transfer_id':1},{'account_id':3,'transfer_id':2},{'account_id':2}]
    batches = 0
    def check_work():
        global batches
        batches += 1
        return 0
    db.set_progress_handler(check_work, 100)
    try:
        annotated=Accounts.annotate_cards(Connection(),rows)
    finally:
        db.set_progress_handler(None,0)
    assert [row.get('card_id') for row in annotated]==[9,None,9]
    assert batches<5,batches
print('OK: busca e histórico consultam os IDs da página e preservam os vínculos com cartões em um histórico de 20 mil transferências.')

with sqlite3.connect(':memory:') as db:
    db.executescript("""
        CREATE TABLE accounts(id INTEGER PRIMARY KEY, cents INTEGER, initial_day TEXT, active INTEGER, name TEXT);
        CREATE TABLE movements(account_id INTEGER, day TEXT, cents INTEGER, deleted INTEGER);
        INSERT INTO accounts VALUES (1,500,'2018-01-01',1,'Conta usada para pagar');
        WITH RECURSIVE d(day) AS (SELECT '2018-01-01' UNION ALL SELECT date(day,'+1 day') FROM d WHERE day<'2026-01-31')
            INSERT INTO movements SELECT 1,day,0,0 FROM d;
        INSERT INTO movements VALUES (1,'2026-02-01',2500,0),(1,'2026-02-07',-300,0),
            (1,'2026-02-09',-1000,0),(1,'2026-02-09',-800,0),(1,'2026-02-09',999,1);
    """)
    payment = CardPayments.bank_state(db,1,'2026-02-01',2000)
    assert payment['signature'][1:]==[2500,[('2026-02-07',-300),('2026-02-09',-1800)]],payment
    assert payment['negative']=={'day':'2026-02-09','cents':-1100},payment
    immediate = CardPayments.bank_state(db,1,'2026-02-01',3100)
    assert immediate['negative']=={'day':'2026-02-01','cents':-100},immediate
print('OK: prévia de pagamento agrega anos anteriores e confere cada saldo posterior com a mesma regra.')

