"""P_IR_GCAP_01: ganho de capital fora da bolsa (dados fictícios em memória)."""
import sqlite3
from investment_gcap import save, remove, report, tax, due_day
from finance_validation import FinanceValidationError

db = sqlite3.connect(':memory:')
assert report(db, 2026)['sales'] == []
assert tax(0) == 0 and tax(-100) == 0
assert tax(100_000_00) == 15_000_00
assert tax(600_000_000) == 500_000_000 * 15 // 100 + 100_000_000 * 175 // 1000
assert due_day('2026-11') == '2026-12-31' and due_day('2026-12') == '2027-01-29' and due_day('2026-01') == '2026-02-27'
car = save(db, dict(id='', asset='Carro QA', kind='veiculo', acquired='2020-01-10', cost='50.000,00', sold='2026-03-05', sale='70000', expenses='1.000,00'))
save(db, dict(id='', asset='Cripto QA', kind='cripto', acquired='2024-01-01', cost='10000', sold='2026-03-20', sale='30000', expenses=''))
save(db, dict(id='', asset='Cripto grande QA', kind='cripto', acquired='2024-01-01', cost='10000', sold='2026-05-20', sale='40000', expenses=''))
r = report(db, 2026)
by = {s['asset']: s for s in r['sales']}
assert by['Carro QA']['gain_cents'] == 19_000_00 and by['Carro QA']['tax_cents'] == 2_850_00
assert by['Cripto QA']['exempt'] and by['Cripto QA']['tax_cents'] == 0
assert not by['Cripto grande QA']['exempt'] and by['Cripto grande QA']['tax_cents'] == 4_500_00
assert [m['month'] for m in r['months']] == ['2026-03', '2026-05'] and r['total_tax_cents'] == 7_350_00
assert r['months'][0]['due_day'] == '2026-04-30'
save(db, dict(id=str(car['id']), asset='Carro QA', kind='veiculo', acquired='2020-01-10', cost='60000', sold='2026-03-05', sale='70000', expenses=''))
assert {s['asset']: s for s in report(db, 2026)['sales']}['Carro QA']['tax_cents'] == 1_500_00
remove(db, dict(id=str(car['id'])))
assert 'Carro QA' not in {s['asset'] for s in report(db, 2026)['sales']}
for bad in (dict(kind='x'), dict(sold='2019-01-01'), dict(sale='-5'), dict(asset='')):
    try:
        save(db, dict(dict(id='', asset='Bem QA', kind='outro', acquired='2020-01-01', cost='1', sold='2026-01-01', sale='2', expenses=''), **bad))
    except FinanceValidationError:
        pass
    else:
        raise AssertionError(bad)
print('APROVADO: GCAP calcula ganho, faixas progressivas, isenção de cripto até R$ 35 mil no mês, vencimento, edição e exclusão.')
