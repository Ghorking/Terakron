"""r78: apuração do imposto de renda (Em teste) com operações fictícias."""
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'runtime'))
from investment_tax import simulate, assess, goods, last_business_day  # noqa: E402


def op(day, kind, name, action, **values):
    base = dict(day=day, account=1, asset=hash(name) % 1000 + 1, kind=kind, name=name, op=action)
    for key in ('quantity', 'bought', 'sold', 'delta'):
        if key in values:
            values[key] = Decimal(values[key])
    base.update(values)
    return base


ops = [
    op('2025-12-10', 'Ação', 'AAAA3', 'buy', quantity=1000, cost=2_000_000),
    op('2026-01-05', 'Ação', 'BBBB4', 'buy', quantity=500, cost=1_000_000),
    # Fevereiro: vendas de ações acima de R$ 20 mil → tributável a 15%.
    op('2026-02-10', 'Ação', 'AAAA3', 'sell', quantity=1000, proceeds=2_490_000, gross=2_500_000, fees=10_000),
    # Março: vendas até R$ 20 mil → ganho isento.
    op('2026-03-10', 'Ação', 'BBBB4', 'sell', quantity=250, proceeds=700_000, gross=700_000, fees=0),
    # FII: prejuízo em abril compensado em maio.
    op('2026-04-01', 'FII', 'CCCC11', 'buy', quantity=100, cost=1_000_000),
    op('2026-04-20', 'FII', 'CCCC11', 'sell', quantity=50, proceeds=400_000, gross=400_000, fees=0),
    op('2026-05-20', 'FII', 'CCCC11', 'sell', quantity=50, proceeds=800_000, gross=800_000, fees=0),
    # Day trade com IRRF de 1%.
    op('2026-06-15', 'Ação', 'DDDD3', 'daytrade', result=10_000, gross=50_000, note='9'),
    # Imposto abaixo de R$ 10 acumula para o mês seguinte.
    op('2026-07-01', 'ETF', 'EEEE11', 'buy', quantity=10, cost=100_000),
    op('2026-07-02', 'ETF', 'EEEE11', 'sell', quantity=5, proceeds=55_000, gross=55_000, fees=0),
    op('2026-08-01', 'ETF', 'EEEE11', 'sell', quantity=5, proceeds=55_000, gross=55_000, fees=0),
    # Venda sem custo conhecido fica fora do cálculo e aparece como pendência.
    op('2026-09-01', 'Ação', 'FFFF3', 'snapshot', quantity=10, cost=None),
    op('2026-09-02', 'Ação', 'FFFF3', 'sell', quantity=10, proceeds=3_000_000, gross=3_000_000, fees=0),
]
sales, trades, warnings, closing = simulate(ops)
irrf = {'2026-02': {'regular': 125, 'day_trade': 0}, '2026-06': {'regular': 0, 'day_trade': 100}}
months, losses = assess(2026, sales, trades, irrf)
by = {m['month']: m for m in months}

feb = by['2026-02']
assert feb['pools']['comum']['result'] == 490_000, feb
assert feb['pools']['comum']['tax'] == 73_500
assert feb['irrf'] == 125 and feb['due'] == 73_375
assert feb['darf'] == {'code': '6015', 'due_day': '2026-03-31'}

mar = by['2026-03']
assert mar['exempt'] and mar['exempt_gain'] == 200_000 and mar['due'] == 0 and mar['darf'] is None

assert by['2026-04']['pools']['fii']['loss_balance'] == 100_000
may = by['2026-05']['pools']['fii']
assert may['result'] == 300_000 and may['compensated'] == 100_000 and may['base'] == 200_000 and may['tax'] == 40_000

jun = by['2026-06']
assert jun['pools']['daytrade']['tax'] == 2_000 and jun['due'] == 1_900

jul, aug = by['2026-07'], by['2026-08']
assert jul['pools']['comum']['tax'] == 750 and jul['due'] == 0 and jul['accumulated'] == 750 and jul['darf'] is None
assert aug['carried_in'] == 750 and aug['due'] == 1_500 and aug['darf']['due_day'] == '2026-09-30'

sep = by['2026-09']
assert sep['uncovered'] and sep['uncovered'][0]['name'] == 'FFFF3' and sep['due'] == 0

assert losses == {'comum': 0, 'fii': 0, 'daytrade': 0}, losses

# Bens e direitos: custo de aquisição em 31/12 do ano anterior e do ano.
rows = {r['name']: r for r in goods(closing, 2026)}
assert rows['AAAA3']['previous'] == 2_000_000 and rows['AAAA3']['current'] == 0
assert rows['BBBB4']['previous'] == 0 and rows['BBBB4']['current'] == 500_000 and rows['BBBB4']['quantity'] == '250'
assert rows['BBBB4']['code'] == '03.01'

# Vencimento no último dia útil do mês (sábado/domingo recuam para sexta).
assert last_business_day(2026, 1).isoformat() == '2026-01-30'
assert last_business_day(2026, 5).isoformat() == '2026-05-29'
import json, sqlite3
from datetime import date
from investment_tax import report

# Integração: notas fictícias em banco em memória (custo médio, taxas, FII, day trade, opção fora do escopo).
db = sqlite3.connect(':memory:')
db.executescript('''
CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT);
INSERT INTO accounts VALUES(1,'Corretora QA');
CREATE TABLE investment_assets(id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE COLLATE NOCASE,kind TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1,revision INTEGER NOT NULL DEFAULT 1);
CREATE TABLE investment_positions(account INTEGER,asset INTEGER,day TEXT NOT NULL,quantity TEXT NOT NULL,PRIMARY KEY(account,asset,day));
CREATE TABLE investment_asset_identifiers(asset INTEGER,field TEXT NOT NULL,value TEXT NOT NULL,PRIMARY KEY(asset,field));
CREATE TABLE investment_notes(id INTEGER PRIMARY KEY,account_id INTEGER NOT NULL,broker TEXT NOT NULL,number TEXT NOT NULL,trading_day TEXT NOT NULL,settlement_day TEXT NOT NULL,document_sha256 TEXT NOT NULL,net_cents INTEGER NOT NULL,fees_cents INTEGER NOT NULL,withholding_cents INTEGER NOT NULL,trades_json TEXT NOT NULL,actor TEXT NOT NULL);
INSERT INTO investment_assets(id,name,kind) VALUES(1,'ALFA QA','Ação'),(2,'BETA11 QA','FII');
INSERT INTO investment_asset_identifiers VALUES(1,'ticker','ALFA3'),(2,'ticker','BETA11');
''')
def trade(side, sec, q, gross, fee=0, dt=0, market='vista', **extra):
    return dict(side=side, security=sec, quantity=q, unit_price=str(gross / q / 100), gross_cents=gross, fee_cents=fee,
                day_trade_quantity=dt, market=market, **extra)
notes = [
    ('1', '2026-01-10', [trade('C', 'ALFA3', 1000, 2_000_000, 500), trade('C', 'BETA11', 100, 1_000_000)], 0),
    ('2', '2026-02-10', [trade('V', 'ALFA3', 1000, 2_600_000, 500)], 130),
    ('3', '2026-03-10', [trade('V', 'BETA11', 50, 600_000), trade('C', 'GAMA4', 10, 10_000, option_month='MAR')], 0),
    ('4', '2026-04-10', [trade('C', 'ALFA3', 100, 100_000, dt=100), trade('V', 'ALFA3', 100, 110_000, dt=100)], 100),
]
for number, day, trades, irrf in notes:
    db.execute("INSERT INTO investment_notes(account_id,broker,number,trading_day,settlement_day,document_sha256,net_cents,fees_cents,withholding_cents,trades_json,actor) VALUES(1,'QA',?,?,?,?,0,0,?,?,'qa')",
               (number, day, day, 'h' + number, irrf, json.dumps(trades)))
db.executescript('CREATE TABLE investment_note_day_trade_irrf(note_id INTEGER PRIMARY KEY,cents INTEGER NOT NULL); INSERT INTO investment_note_day_trade_irrf VALUES(4,100);')
r = report(db, 2026, None, date(2026, 12, 10))
m = {x['month']: x for x in r['months']}
assert m['2026-02']['pools']['comum']['result'] == 2_599_500 - 2_000_500, m['2026-02']
assert m['2026-02']['due'] == 89_850 - 130
assert m['2026-03']['pools']['fii']['result'] == 100_000 and m['2026-03']['due'] == 20_000
assert m['2026-04']['pools']['daytrade']['result'] == 10_000 and m['2026-04']['due'] == 1_900, m['2026-04']
assert any('GAMA4' in w and 'fora da apuração' in w for w in r['warnings']), r['warnings']
goods = {g['name']: g for g in r['goods']}
assert goods['BETA11 QA']['current'] == 500_000 and goods['BETA11 QA']['quantity'] == '50', goods
assert r['darf_total'] == 89_720 + 20_000 + 1_900


# r79: ajustes manuais salvos por mês (perdas acumuladas, IRRF não descontado, multa e juros).
from investment_tax import save_month, annual, clean_adjustments
save_month(db, {'month': '2026-02', 'adjustments': json.dumps({'comum.losses': 100_000, 'comum.irrf_extra': 500,
                                                                 'penalty': 1_000, 'interest': 200})}, 'qa')
r2 = report(db, 2026, None, date(2026, 12, 10))
feb2 = r2['months'][1]
assert feb2['saved'] and feb2['pools']['comum']['losses_before'] == 100_000 and feb2['pools']['comum']['compensated'] == 100_000
base = 599_000 - 100_000
assert feb2['pools']['comum']['base'] == base and feb2['pools']['comum']['tax'] == 74_850
assert feb2['pools']['comum']['irrf'] == 630 and feb2['due'] == 74_220 and feb2['total'] == 75_420, feb2
# Com filtro de conta, os ajustes do titular não entram e a tela não permite salvar.
assert report(db, 2026, 1, date(2026, 12, 10))['editable'] is False
save_month(db, {'month': '2026-02', 'adjustments': 'remover'}, 'qa')
assert not report(db, 2026, None, date(2026, 12, 10))['months'][1]['saved']
for bad in ('{"comum.losses": -1}', '{"x": 1}', '{"penalty": 1.5}'):
    try:
        clean_adjustments(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(bad)
a = annual(db, 2026, None, date(2026, 12, 10))
assert [g['kind'] for g in a['groups']] == ['FII'] and a['groups'][0]['current'] == 500_000, a['groups']
assert a['groups'][0]['rows'][0]['average'] == '100.00000000'
assert a['summary'][1]['comum'] == 599_000 and a['summary'][2]['fii'] == 100_000
print('APROVADO: apuração mensal (isenção, day trade, compensação, IRRF, mínimo do DARF) e bens e direitos.')
