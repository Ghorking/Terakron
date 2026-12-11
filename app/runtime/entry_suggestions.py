"""1.0088 r21: sugestões do histórico ao digitar a descrição do Novo lançamento (conta corrente).

Agrupa lançamentos parecidos pela descrição normalizada, natureza e conta, e ordena por frequência e recência.
Somente leitura e restrito ao banco do espaço de trabalho; não usa IA externa.
"""
from datetime import date

from entry_templates import EntryTemplates

SCAN = 3000
LIMIT = 8


def _matches(search, query):
    if search.startswith(query):
        return 2
    words = query.split()
    targets = search.split()
    if words and all(any(t.startswith(w) for t in targets) for w in words):
        return 1
    return 0


def history(db, query, today=None):
    q = EntryTemplates.normalize(query or '')
    if len(q) < 2:
        return []
    today = today or date.today()
    rows = db.execute('''SELECT m.description,m.account_id,m.category_id,m.contact_id,m.payment_method_id,m.cents,m.day
        FROM movements m
        WHERE m.deleted=0 AND m.transfer_id IS NULL AND m.cents<>0
          AND NOT EXISTS(SELECT 1 FROM cards c WHERE c.account_id=m.account_id)
          AND NOT EXISTS(SELECT 1 FROM reversals r WHERE r.movement_id=m.id OR r.original_movement_id=m.id)
        ORDER BY m.day DESC,m.id DESC LIMIT ?''', (SCAN,)).fetchall()
    groups = {}
    for description, account, category, contact, method, cents, day in rows:
        if not description:
            continue
        search = EntryTemplates.normalize(description)
        hit = _matches(search, q)
        if not hit:
            continue
        kind = 'income' if cents > 0 else 'expense'
        key = (search, kind, account)
        group = groups.get(key)
        if group is None:
            # Linhas vêm da mais recente para a mais antiga: a primeira define os dados sugeridos.
            groups[key] = group = dict(description=description, kind=kind, account_id=account, category_id=category,
                                       contact_id=contact, payment_method_id=method, amount_cents=abs(cents),
                                       last_day=day, count=0, hit=hit)
        else:
            for field, value in (('category_id', category), ('contact_id', contact), ('payment_method_id', method)):
                if group[field] is None and value is not None:
                    group[field] = value
        group['count'] += 1

    def score(group):
        try:
            age = (today - date.fromisoformat(str(group['last_day'])[:10])).days
        except ValueError:
            age = 3650
        recency = 1 / (1 + max(age, 0) / 30)
        return (group['hit'], group['count'] + 3 * recency)

    ranked = sorted(groups.values(), key=score, reverse=True)[:LIMIT]
    for group in ranked:
        group.pop('hit')
    return ranked
