"""P_PREV_DETECTAR_RECORRENCIAS_01: encontra no histórico lançamentos que se repetem, sem gravar nada.

Critérios: mesma conta, mesmo sentido (receita ou despesa) e descrição equivalente (sem acentos, números de parcela,
datas e códigos); ao menos 3 ocorrências realizadas; intervalo regular semanal, mensal ou anual; valor estável ou
variável (a média das 3 últimas ocorrências fica indicada). Ficam de fora transferências, estornos, lançamentos
excluídos, lançamentos já gerados por uma recorrência e grupos que já têm recorrência ativa equivalente.
Não usa IA externa nem dados de outros espaços de trabalho.
"""
import re
import unicodedata
from datetime import date, timedelta
from statistics import median

MIN_OCCURRENCES = 3
BANDS = (('week', 1, 5, 9), ('month', 1, 26, 35), ('month', 2, 55, 66), ('month', 3, 84, 98), ('year', 1, 355, 375))
STABLE_RATIO = 0.10
LOOKBACK_DAYS = 1100  # cobre três vencimentos anuais


def normalize(text):
    """Chave de agrupamento: minúsculas, sem acentos, sem datas, números de parcela e códigos longos."""
    plain = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode().lower()
    plain = re.sub(r'\b(parc(ela)?|prest(acao)?)\s*\d+\s*(de|/)\s*\d+\b', ' ', plain)
    plain = re.sub(r'\b\d{1,2}[/.-]\d{1,2}([/.-]\d{2,4})?\b', ' ', plain)
    plain = re.sub(r'\b\d+\s*/\s*\d+\b', ' ', plain)
    plain = re.sub(r'[a-z]*\d[a-z0-9]*', ' ', plain)
    plain = re.sub(r'[^a-z ]+', ' ', plain)
    return ' '.join(word for word in plain.split() if len(word) > 1)


def display_name(text):
    """Descrição para a recorrência: a mais recente, sem datas e números de parcela que mudariam a cada mês."""
    clean = re.sub(r'(?i)\b(parc(ela)?|prest(a[cç][aã]o)?)\s*\d+\s*(de|/)\s*\d+\b', ' ', text or '')
    clean = re.sub(r'\b\d{1,2}[/.-]\d{1,2}([/.-]\d{2,4})?\b|\b\d{1,2}/\d{4}\b', ' ', clean)
    clean = ' '.join(clean.split()).strip(' -·/')
    return clean or (text or '').strip()


def _exists(db, name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def _columns(db, table):
    return {row[1] for row in db.execute(f'PRAGMA table_info({table})')}


def _frequency(days):
    gaps = [(b - a).days for a, b in zip(days, days[1:])]
    for frequency, interval, low, high in BANDS:
        inside = [gap for gap in gaps if low <= gap <= high]
        if len(inside) >= max(2, round(len(gaps) * 0.75)):
            return frequency, interval, gaps
    return None, None, gaps


def _next_day(last, frequency, interval, day_of_month):
    if frequency == 'week':
        return last + timedelta(days=7 * interval)
    if frequency == 'year':
        try:
            return last.replace(year=last.year + interval)
        except ValueError:
            return last.replace(year=last.year + interval, day=28)
    month = last.month - 1 + interval
    year, month = last.year + month // 12, month % 12 + 1
    from calendar import monthrange
    return date(year, month, min(day_of_month, monthrange(year, month)[1]))


def detect(db, today, account_id=None):
    """Lista candidatos a recorrência, do mais frequente ao menos frequente. Somente leitura."""
    if not _exists(db, 'movements'):
        return []
    columns = _columns(db, 'movements')
    start = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
    where = ['day BETWEEN ? AND ?']
    params = [start, today.isoformat()]
    for column, clause in (('deleted', 'deleted=0'), ('transfer_id', 'transfer_id IS NULL'), ('recurrence_id', 'recurrence_id IS NULL')):
        if column in columns:
            where.append(clause)
    if _exists(db, 'reversals'):
        where.append('id NOT IN (SELECT movement_id FROM reversals WHERE movement_id IS NOT NULL '
                     'UNION SELECT original_movement_id FROM reversals WHERE original_movement_id IS NOT NULL)')
    if account_id is not None:
        where.append('account_id=?')
        params.append(account_id)
    category = 'category_id' if 'category_id' in columns else 'NULL'
    rows = db.execute(f'SELECT id,account_id,description,day,cents,{category} FROM movements WHERE {" AND ".join(where)} '
                      'ORDER BY day,id LIMIT 20000', params).fetchall()
    groups = {}
    for movement_id, account, description, day, cents, category_id in rows:
        key = normalize(description)
        if not key:
            continue
        groups.setdefault((account, cents > 0, key), []).append((date.fromisoformat(day), cents, description, movement_id, category_id))
    existing = ignored(db)
    if _exists(db, 'recurrences'):
        active = 'active=1' if 'active' in _columns(db, 'recurrences') else '1'
        for account, description, kind in db.execute(f'SELECT account_id,description,kind FROM recurrences WHERE {active}'):
            existing.add((account, kind == 'income', normalize(description)))
    candidates = []
    for (account, income, key), items in groups.items():
        if len(items) < MIN_OCCURRENCES or (account, income, key) in existing:
            continue
        by_day = {}
        for item in items:
            by_day.setdefault(item[0], item)
        items = sorted(by_day.values())
        if len(items) < MIN_OCCURRENCES:
            continue
        days = [item[0] for item in items]
        frequency, interval, gaps = _frequency(days)
        if not frequency:
            continue
        values = [abs(item[1]) for item in items]
        middle = median(values)
        variable = middle > 0 and (max(values) - min(values)) / middle > STABLE_RATIO
        last3 = values[-3:]
        average = round(sum(last3) / len(last3))
        day_of_month = round(median(day.day for day in days))
        last = days[-1]
        categories = [item[4] for item in items if item[4] is not None]
        candidates.append(dict(
            account_id=account, kind='income' if income else 'expense', key=key, description=display_name(items[-1][2]),
            frequency=frequency, interval=interval, day_of_month=day_of_month,
            cents=average if variable else round(middle), variable=variable,
            average_last3_cents=average, value_source='média das 3 últimas ocorrências' if variable else 'valor habitual',
            occurrences=len(items), first_day=days[0].isoformat(), last_day=last.isoformat(),
            next_day=_next_day(last, frequency, interval, day_of_month).isoformat(),
            category_id=max(set(categories), key=categories.count) if categories else None,
            movement_ids=[item[3] for item in items[-6:]]))
    candidates.sort(key=lambda c: (-c['occurrences'], c['description'].lower()))
    return candidates

# P_PREV_CONFIRMAR_CANDIDATOS_01: "Ignorar" fica guardado no espaço de trabalho e o candidato não volta.
DECISIONS = '''CREATE TABLE IF NOT EXISTS recurrence_candidate_decisions(
    account_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('income','expense')), key TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision='ignored'), created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(account_id, kind, key))'''


def ignored(db):
    if not _exists(db, 'recurrence_candidate_decisions'):
        return set()
    return {(account, kind == 'income', key) for account, kind, key in
            db.execute("SELECT account_id,kind,key FROM recurrence_candidate_decisions WHERE decision='ignored'")}


def ignore(db, data):
    """Grava a decisão de ignorar um candidato. Valida que a conta existe e que a chave é de um candidato normalizado."""
    from finance_validation import FinanceValidationError
    account, kind, key = data.get('account', ''), data.get('kind', ''), data.get('key', '')
    if not re.fullmatch(r'[1-9][0-9]{0,18}', account) or kind not in ('income', 'expense') or not key or len(key) > 200 or normalize(key) != key:
        raise FinanceValidationError('Confira o lançamento recorrente que você quer ignorar.')
    if not db.execute('SELECT 1 FROM accounts WHERE id=?', (int(account),)).fetchone():
        raise FinanceValidationError('Conta não encontrada.')
    db.execute(DECISIONS)
    db.execute("INSERT OR IGNORE INTO recurrence_candidate_decisions(account_id,kind,key,decision) VALUES(?,?,?,'ignored')",
               (int(account), kind, key))
    return {'saved': True}
