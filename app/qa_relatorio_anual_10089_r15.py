"""1.0089 r15: relatório anual de vendas/resgates e proventos (dados fictícios em memória)."""
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
import investment_review  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE investment_assets(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE lifecycle_entries(id INTEGER PRIMARY KEY, deleted INTEGER DEFAULT 0);
CREATE TABLE investment_disposals(id INTEGER PRIMARY KEY, account INTEGER, asset INTEGER, cash_account INTEGER, operation TEXT,
  day TEXT, settlement_day TEXT, quantity TEXT, cents INTEGER, receipt TEXT, entry_id INTEGER);
CREATE TABLE investment_disposal_costs(entry_id INTEGER PRIMARY KEY, gross_cents INTEGER, irrf_cents INTEGER, iof_cents INTEGER, other_costs_cents INTEGER);
INSERT INTO investment_assets VALUES(1,'ALFA3 QA'),(2,'Fundo QA');
INSERT INTO lifecycle_entries VALUES(1,0),(2,0),(3,1),(4,0);
INSERT INTO investment_disposals VALUES(1,10,1,10,'sale','2026-03-02','2026-03-04','10',99000,'',1);
INSERT INTO investment_disposals VALUES(2,10,1,10,'sale','2026-05-02','2026-05-04','2.5',25000,'',2);
INSERT INTO investment_disposals VALUES(3,10,1,10,'sale','2026-06-02','2026-06-04','1',100,'',3);
INSERT INTO investment_disposals VALUES(4,10,2,10,'redeem','2025-06-02','2025-06-04','1',500,'',4);
INSERT INTO investment_disposal_costs VALUES(1,100000,500,0,500);
''')
investment_review.list_rows = None
import investment_payouts  # noqa: E402
investment_payouts.list_rows = lambda *a, **k: [
    dict(status='recebido', asset=1, name='ALFA3 QA', payout_type='dividend', cents=1200),
    dict(status='recebido', asset=1, name='ALFA3 QA', payout_type='dividend', cents=800),
    dict(status='previsto', asset=1, name='ALFA3 QA', payout_type='jcp', cents=999)]
r = investment_review.review(db, 'relatorio-anual', '2026-01', None, date(2026, 12, 12))
assert r['year'] == 2026, r
assert len(r['disposals']) == 1, r
d = r['disposals'][0]
assert d['count'] == 2 and d['quantity'] == '12.5', d
assert d['gross_cents'] == 125000 and d['irrf_cents'] == 500 and d['other_costs_cents'] == 500 and d['net_cents'] == 124000, d
assert r['payouts'] == [dict(asset=1, name='ALFA3 QA', payout_type='dividend', count=2, cents=2000)], r['payouts']
print('APROVADO: relatório anual (vendas com e sem custos, excluídos e outro ano ignorados, proventos só recebidos).')
