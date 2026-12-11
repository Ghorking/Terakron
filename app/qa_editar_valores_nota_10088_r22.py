"""1.0088 r22: Editar nota com todos os valores editáveis (operações, pregão, conta, IRRF, líquido e opções)."""
import sqlite3
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root / 'runtime'))
from investment_note_edit import edited_values  # noqa: E402
from finance_validation import FinanceValidationError  # noqa: E402

db = sqlite3.connect(':memory:')
db.executescript('''CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,active INT,account_type TEXT);
    INSERT INTO accounts VALUES(1,'XP',1,'brokerage'),(2,'Conta corrente',1,'checking'),(3,'BTG',1,'investment');
    CREATE TABLE investment_assets(id INTEGER PRIMARY KEY,name TEXT,kind TEXT);
    INSERT INTO investment_assets VALUES(10,'LFTS11 Fundo','ETF de renda fixa'),(11,'PETR4 Petrobras','Ação');
    CREATE TABLE investment_asset_identifiers(asset INT,field TEXT,value TEXT);
    INSERT INTO investment_asset_identifiers VALUES(10,'ticker','LFTS11'),(11,'ticker','PETR4');''')
note = dict(trading_day='2026-01-12', net_cents=1021737, withholding_cents=0, account_id=1,
            trades=[dict(side='V', security='INVESTO LFTS F11', market='vista', quantity=70, unit_price='146.09',
                         gross_cents=1022630, b3_cents=280, other_cents=613, fee_cents=893,
                         instrument={'ticker': 'LFTS11'})])


def refused(values, items, text):
    try:
        edited_values(db, note, values, items)
    except FinanceValidationError as error:
        assert text in str(error), error
    else:
        raise AssertionError(text)


header, trades = edited_values(db, note, {}, [])
assert header['net_cents'] == 1021737 and trades == note['trades']
header, trades = edited_values(db, note, {'net_cents': 1021000, 'withholding_cents': 50, 'trading_day': '2026-01-13',
                                          'account_id': 3, 'deduct': False},
                               [{'ticker': 'lfts11', 'quantity': 71, 'unit_price': '146.10', 'gross_cents': 1037310,
                                 'b3_cents': 300, 'other_cents': 600}])
t, = trades
assert (t['quantity'], t['unit_price'], t['gross_cents'], t['fee_cents']) == (71, '146.10', 1037310, 900)
assert header['account_id'] == 3 and header['trading_day'] == '2026-01-13' and header['withholding_cents'] == 50
assert note['trades'][0]['quantity'] == 70  # original preservado
_, (t,) = edited_values(db, note, {}, [{'ticker': 'PETR4'}])
assert t['asset_id'] == 11 and t['instrument']['ticker'] == 'PETR4' and t['security'] == 'PETR4 Petrobras'
refused({}, [{'ticker': 'XXXX11'}], 'não está cadastrado')
refused({}, [{'quantity': 0}], 'quantidade')
refused({}, [{'unit_price': '1,5'}], 'preço')
refused({}, [{'gross_cents': -1}], 'valor bruto')
refused({}, [{}, {}], 'quantidade de operações')
refused({'account_id': 2}, [], 'conta de investimento')
refused({'trading_day': '12/01/2026'}, [], 'pregão')
refused({'withholding_cents': -5}, [], 'IRRF')
refused({'deduct': 'sim'}, [], 'Descontar IRRF')
refused({'outro': 1}, [], 'valores da nota')
day_trade = dict(note, trades=[dict(note['trades'][0], day_trade_quantity=10)])
try:
    edited_values(db, day_trade, {}, [{'quantity': 60}])
except FinanceValidationError as error:
    assert 'day trade' in str(error)
else:
    raise AssertionError('day trade')

http = (root / 'runtime' / 'beta_access_http.py').read_text('utf-8')
assert "if write and write[1]=='investment-note-edit':\n                list_fields=('items',)" in http
source = (root / 'runtime' / 'investment_note_edit.py').read_text('utf-8')
assert 'O líquido mudou de sinal' in source and 'record_divergence' in source and 'can_deduct=bool(proof)' in source
edit = (root / 'outputs' / 'layouts-notas' / 'editar-nota.js').read_text('utf-8')
assert "MoneyInput.attach(netInput,true)" in edit and "values:JSON.stringify(values),items" in edit
assert "'Líquido calculado'" in edit and "'Diferença'" in edit
assert 'Editar nota' in (root / 'runtime' / 'help_tutorials.py').read_text('utf-8')
print('APROVADO: Editar nota com operações, pregão, conta, IRRF, líquido e opções editáveis, com recálculo e diferença.')
