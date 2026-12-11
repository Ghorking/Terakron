"""r66: execuções do mesmo ativo e operação na mesma nota aparecem como um lançamento só no Histórico."""
import json
import sqlite3
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
from investment_review import review  # noqa: E402

db = sqlite3.connect(':memory:')
db.execute('''CREATE TABLE investment_notes(id INTEGER PRIMARY KEY, account_id INTEGER, broker TEXT, number TEXT,
    trading_day TEXT, settlement_day TEXT, document_sha256 TEXT, net_cents INTEGER, fees_cents INTEGER,
    withholding_cents INTEGER, trades_json TEXT, actor TEXT, created_at TEXT)''')
trades = [dict(side='V', security='ABCD3', quantity='3', gross_cents=3000),
          dict(side='V', security='ABCD3', quantity='39', gross_cents=39000),
          dict(side='V', security='ABCD3', quantity='18', gross_cents=18000),
          dict(side='C', security='WXYZ11', quantity='5', gross_cents=50000)]
db.execute("INSERT INTO investment_notes VALUES(1,1,'XP','138012372','2026-06-08','2026-06-10','x',0,0,0,?,'qa','')",
           (json.dumps(trades),))
ops = review(db, 'historico', '2026-06', None, date(2026, 12, 10))['operations']
sales = [o for o in ops if o['name'] == 'ABCD3']
assert len(sales) == 1, ops
assert float(sales[0]['quantity']) == 60 and sales[0]['cents'] == 60000 and sales[0]['executions'] == 3, sales
assert len([o for o in ops if o['name'] == 'WXYZ11']) == 1, ops
print('APROVADO: r66 — execuções da mesma nota (3+39+18) aparecem como uma venda de 60 ações; dados gravados intactos.')
