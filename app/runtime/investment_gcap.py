"""P_IR_GCAP_01 (11/12/2026): ganho de capital na venda de bens fora da bolsa, no estilo do programa GCAP.

Função em teste: o cálculo é auxiliar e deve ser conferido no programa Ganhos de Capital da Receita Federal.
Alíquotas progressivas por faixa de ganho (Lei 13.259/2016) e isenção de criptoativos com alienações
de até R$ 35 mil no mês. Outras isenções (único imóvel, reinvestimento, pequeno valor) ficam com o titular.
"""
import re
from datetime import date, timedelta

from finance_validation import FinanceValidationError

KINDS = {'imovel': 'Imóvel', 'veiculo': 'Veículo', 'cripto': 'Criptoativo', 'outro': 'Outro bem'}
BRACKETS = ((500_000_000, 1500), (1_000_000_000, 1750), (3_000_000_000, 2000), (None, 2250))  # centavos, bp
CRYPTO_EXEMPT_CENTS = 3_500_000


def ensure(db):
    db.execute('''CREATE TABLE IF NOT EXISTS gcap_sales(id INTEGER PRIMARY KEY,asset TEXT NOT NULL,kind TEXT NOT NULL,
        acquired TEXT NOT NULL,cost_cents INTEGER NOT NULL CHECK(cost_cents>=0),sold TEXT NOT NULL,
        sale_cents INTEGER NOT NULL CHECK(sale_cents>0),expenses_cents INTEGER NOT NULL DEFAULT 0 CHECK(expenses_cents>=0),
        deleted INTEGER NOT NULL DEFAULT 0)''')


def _money(text, field, *, required=True):
    value = str(text or '').replace('R$', '').replace(' ', '')
    if not value:
        if required:
            raise FinanceValidationError('Informe o valor.', field=field)
        return 0
    if ',' in value:
        value = value.replace('.', '').replace(',', '.')
    if not re.fullmatch(r'\d{1,13}(\.\d{1,2})?', value):
        raise FinanceValidationError('Informe um valor em reais, sem sinal negativo.', field=field)
    return round(float(value) * 100)


def _day(text, field):
    try:
        return date.fromisoformat(str(text)).isoformat()
    except ValueError:
        raise FinanceValidationError('Informe a data em DD/MM/AAAA.', field=field) from None


def tax(gain_cents):
    """Imposto progressivo por faixa sobre o ganho (centavos)."""
    if gain_cents <= 0:
        return 0
    total, floor = 0, 0
    for ceiling, rate in BRACKETS:
        top = gain_cents if ceiling is None else min(gain_cents, ceiling)
        if top > floor:
            total += (top - floor) * rate
        if ceiling is None or gain_cents <= ceiling:
            break
        floor = ceiling
    return (total + 5000) // 10000


def due_day(month):
    """Último dia útil (segunda a sexta) do mês seguinte ao da alienação."""
    year, mon = int(month[:4]), int(month[5:7])
    first_after = date(year + (mon + 1) // 12, (mon + 1) % 12 + 1, 1)
    day = first_after - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day.isoformat()


def save(db, v):
    ensure(db)
    kind = v.get('kind', '')
    if kind not in KINDS:
        raise FinanceValidationError('Escolha o tipo do bem.', field='kind')
    asset = str(v.get('asset', '')).strip()
    if not asset or len(asset) > 120:
        raise FinanceValidationError('Informe o bem vendido (até 120 caracteres).', field='asset')
    acquired, sold = _day(v.get('acquired'), 'acquired'), _day(v.get('sold'), 'sold')
    if sold < acquired:
        raise FinanceValidationError('A data da venda precisa ser igual ou posterior à da aquisição.', field='sold')
    cost, sale = _money(v.get('cost'), 'cost'), _money(v.get('sale'), 'sale')
    expenses = _money(v.get('expenses'), 'expenses', required=False)
    if sale <= 0:
        raise FinanceValidationError('Informe o valor da venda.', field='sale')
    values = (asset, kind, acquired, cost, sold, sale, expenses)
    identity = str(v.get('id') or '')
    if identity:
        if not identity.isdigit() or not db.execute('SELECT 1 FROM gcap_sales WHERE id=? AND deleted=0', (int(identity),)).fetchone():
            raise FinanceValidationError('A venda não foi encontrada. Atualize a página.')
        db.execute('UPDATE gcap_sales SET asset=?,kind=?,acquired=?,cost_cents=?,sold=?,sale_cents=?,expenses_cents=? WHERE id=?',
                   values + (int(identity),))
        return {'id': int(identity)}
    return {'id': db.execute('INSERT INTO gcap_sales(asset,kind,acquired,cost_cents,sold,sale_cents,expenses_cents) VALUES(?,?,?,?,?,?,?)',
                             values).lastrowid}


def remove(db, v):
    ensure(db)
    identity = str(v.get('id') or '')
    if not identity.isdigit() or not db.execute('UPDATE gcap_sales SET deleted=1 WHERE id=? AND deleted=0', (int(identity),)).rowcount:
        raise FinanceValidationError('A venda não foi encontrada. Atualize a página.')
    return {'id': int(identity), 'deleted': True}


def report(db, year):
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='gcap_sales'").fetchone()
    rows = [] if not exists else db.execute('''SELECT id,asset,kind,acquired,cost_cents,sold,sale_cents,expenses_cents
        FROM gcap_sales WHERE deleted=0 AND sold>=? AND sold<? ORDER BY sold,id''', (f'{year}-01-01', f'{year+1}-01-01')).fetchall()
    crypto_month = {}
    for r in rows:
        if r[2] == 'cripto':
            crypto_month[r[5][:7]] = crypto_month.get(r[5][:7], 0) + r[6]
    sales, months = [], {}
    for identity, asset, kind, acquired, cost, sold, sale, expenses in rows:
        gain = sale - expenses - cost
        exempt = kind == 'cripto' and crypto_month[sold[:7]] <= CRYPTO_EXEMPT_CENTS
        due = 0 if exempt else tax(gain)
        sales.append(dict(id=identity, asset=asset, kind=kind, kind_label=KINDS[kind], acquired=acquired, cost_cents=cost,
                          sold=sold, sale_cents=sale, expenses_cents=expenses, gain_cents=gain, exempt=exempt, tax_cents=due))
        month = months.setdefault(sold[:7], dict(month=sold[:7], sale_cents=0, gain_cents=0, tax_cents=0, due_day=due_day(sold[:7])))
        month['sale_cents'] += sale
        month['gain_cents'] += gain
        month['tax_cents'] += due
    return dict(year=year, sales=sales, months=list(months.values()), kinds=KINDS,
                total_tax_cents=sum(m['tax_cents'] for m in months.values()))
