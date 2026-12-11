"""1.0088 r37: preferências por série recorrente.

- statement=0: a série aparece somente no Orçamento (metas), não no Extrato
  nem na projeção de saldo.
- variable=1: as ocorrências pendentes usam a média das 3 últimas realizadas.
"""
from finance_validation import FinanceValidationError

TABLE = ('CREATE TABLE IF NOT EXISTS recurrence_settings('
         'recurrence_id INTEGER PRIMARY KEY REFERENCES recurrences(id),'
         'statement INTEGER NOT NULL DEFAULT 1 CHECK(statement IN (0,1)),'
         'variable INTEGER NOT NULL DEFAULT 0 CHECK(variable IN (0,1)))')
AVERAGE_OF = 3


def _exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recurrence_settings'").fetchone()


def all_settings(db):
    if not _exists(db):
        return {}
    return {rid: dict(statement=bool(statement), variable=bool(variable))
            for rid, statement, variable in db.execute('SELECT recurrence_id,statement,variable FROM recurrence_settings')}


def save(db, rid, statement=True, variable=False):
    if type(statement) is not bool or type(variable) is not bool:
        raise FinanceValidationError('Preferência da recorrência inválida.')
    db.execute(TABLE)
    if statement and not variable:
        db.execute('DELETE FROM recurrence_settings WHERE recurrence_id=?', (rid,))
        return
    db.execute('INSERT INTO recurrence_settings(recurrence_id,statement,variable) VALUES (?,?,?) '
               'ON CONFLICT(recurrence_id) DO UPDATE SET statement=excluded.statement,variable=excluded.variable',
               (rid, int(statement), int(variable)))


def averages(db, rids):
    """Média (centavos, positiva) das 3 últimas ocorrências realizadas de cada série."""
    result = {}
    for rid in rids:
        values = [abs(cents) for cents, in db.execute(
            'SELECT cents FROM movements WHERE recurrence_id=? AND deleted=0 '
            'ORDER BY day DESC, occurrence_number DESC LIMIT ?', (rid, AVERAGE_OF))]
        if values:
            result[rid] = dict(cents=round(sum(values) / len(values)), samples=len(values))
    return result


def apply(db, rows):
    """Marca as linhas de Recurrences.scheduled e troca o valor das pendentes das séries variáveis."""
    settings = all_settings(db)
    if not settings:
        return rows
    variable = averages(db, {rid for rid, item in settings.items() if item['variable']})
    for row in rows:
        item = settings.get(row['id'])
        if not item:
            continue
        row['show_in_statement'] = item['statement']
        if item['variable']:
            row['variable_amount'] = True
            average = variable.get(row['id'])
            if average and not row.get('realized'):
                row['series_cents'] = row['cents']
                row['cents'] = average['cents']
                row['average_samples'] = average['samples']
    return rows


def budget_scheduled(db, recurrences, report, month):
    """Soma, por categoria, as ocorrências previstas do mês para exibir no Orçamento."""
    cards = {row[0] for row in db.execute('SELECT account_id FROM cards')}
    if not db.execute('SELECT 1 FROM recurrences WHERE active=1 LIMIT 1').fetchone():
        return report
    sums = {}
    for item in recurrences.scheduled(month, pending_only=True):
        if item['account_id'] in cards or item.get('category_id') is None:
            continue
        key = (item['category_id'], item['kind'])
        sums[key] = sums.get(key, 0) + item['cents']

    def mark(row):
        own = sums.get((row.get('category_id'), row.get('kind')), 0)
        total = own + sum(mark(child) for child in row.get('children') or ())
        if total:
            row['scheduled'] = total
        return total if not row.get('direct') else 0
    for row in report.get('rows', ()):
        mark(row)
    return report


# 1.0088 r38: consultar e alterar as opções de séries já existentes.
def series(db):
    """Séries ativas de receita/despesa fora de cartões, com as opções atuais."""
    settings = all_settings(db)
    rows = db.execute('''SELECT r.id,r.description,r.kind,r.cents,r.category_id,r.frequency,r.interval,r.count,a.id,a.name
        FROM recurrences r JOIN accounts a ON a.id=r.account_id
        WHERE r.active=1 AND r.kind IN ('income','expense')
          AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=r.account_id)
        ORDER BY r.description COLLATE NOCASE, r.id''').fetchall()
    averages_by = averages(db, {row[0] for row in rows if settings.get(row[0], {}).get('variable')})
    result = []
    for rid, description, kind, cents, category, frequency, interval, count, account_id, account in rows:
        item = settings.get(rid, dict(statement=True, variable=False))
        result.append(dict(id=rid, description=description, kind=kind, cents=cents, category_id=category,
                           frequency=frequency, interval=interval, count=count, account_id=account_id, account=account,
                           show_in_statement=item['statement'], variable_amount=item['variable'],
                           average_cents=averages_by.get(rid, {}).get('cents')))
    return result


def update(db, data):
    rid = data.get('recurrence_id')
    if type(rid) is not int or rid < 1:
        raise FinanceValidationError('Série inválida.')
    row = db.execute('SELECT kind,active,account_id FROM recurrences WHERE id=?', (rid,)).fetchone()
    if not row or not row[1] or row[0] not in ('income', 'expense'):
        raise FinanceValidationError('Série não encontrada ou encerrada.')
    if db.execute('SELECT 1 FROM cards WHERE account_id=?', (row[2],)).fetchone():
        raise FinanceValidationError('Use o fluxo próprio para cartões.')
    save(db, rid, data.get('show_in_statement'), data.get('variable_amount'))
    return dict(id=rid, show_in_statement=data['show_in_statement'], variable_amount=data['variable_amount'])
