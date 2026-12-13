"""Planos do TeraKron e limite mensal de lançamentos (1.0089 r39).

Regras aprovadas pelo titular em 13/12/2026:
- Básico grátis até 40 lançamentos por mês; Standard até 100; Avançado ilimitado.
- Promoção Natal2026: os 50 primeiros cadastros com o código recebem 1 ano do site completo.
- Contas anteriores a esta regra (plano vazio) continuam sem limite: nenhuma funcionalidade é retirada.

O limite só é verificado quando uma gravação cria lançamentos novos. Edições, exclusões e
lançamentos já existentes nunca são bloqueados. Transferências contam uma vez.
"""
import re
from finance_validation import FinanceValidationError

PLANS = {
    'basico': ('Básico', 40),
    'standard': ('Standard', 100),
    'avancado': ('Avançado', None),
    'completo': ('Completo (promoção Natal2026)', None),
}
PROMO_CODE = 'NATAL2026'
PROMO_SLOTS = 50
PROMO_SECONDS = 365 * 86400
USER_COLUMNS = (
    ('plan', 'TEXT'),
    ('plan_until', 'REAL'),
    ('promo_code', 'TEXT'),
    ('promo_claimed_at', 'REAL'),
)


class PlanLimitReached(FinanceValidationError):
    def __init__(self,message):super().__init__(message,code='PLANO_LIMITE')


def install(db):
    """Colunas opcionais: versões anteriores ignoram colunas extras."""
    columns = {row[1] for row in db.execute('PRAGMA table_info(beta_users)')}
    for name, declaration in USER_COLUMNS:
        if name not in columns:
            db.execute(f'ALTER TABLE beta_users ADD COLUMN {name} {declaration}')
    flows = {row[1] for row in db.execute('PRAGMA table_info(beta_signup_flows)')}
    if 'promo_code' not in flows:
        db.execute('ALTER TABLE beta_signup_flows ADD COLUMN promo_code TEXT')


def normalize_promo(value):
    """Retorna o código canônico, None para vazio, ou ValueError para código desconhecido."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('Código promocional inválido. Confira e tente de novo, ou deixe o campo em branco.')
    value = re.sub(r'\s+', '', value).upper()
    if not value:
        return None
    if value != PROMO_CODE:
        raise ValueError('Código promocional inválido. Confira e tente de novo, ou deixe o campo em branco.')
    return value


def promo_claimed(db):
    return db.execute('SELECT count(*) FROM beta_users WHERE promo_code=?', (PROMO_CODE,)).fetchone()[0]


def promo_available(db):
    return promo_claimed(db) < PROMO_SLOTS


def grant_new_account(db, user_id, promo, now):
    """Plano de um cadastro público novo, na mesma transação que cria o usuário.

    Retorna True quando a promoção foi concedida. A contagem das vagas acontece sob BEGIN IMMEDIATE,
    então dois cadastros simultâneos não ultrapassam as 50 vagas.
    """
    granted = promo == PROMO_CODE and promo_available(db)
    if granted:
        db.execute('UPDATE beta_users SET plan=?,promo_code=?,promo_claimed_at=?,plan_until=? WHERE id=?',
                   ('basico', PROMO_CODE, now, now + PROMO_SECONDS, user_id))
    else:
        db.execute("UPDATE beta_users SET plan='basico' WHERE id=?", (user_id,))
    return granted


def _columns_ready(db):
    return {'plan', 'plan_until', 'promo_code'} <= {row[1] for row in db.execute('PRAGMA table_info(beta_users)')}


def effective(row, now):
    """(chave, nome, limite) a partir de (plan, plan_until, promo_code). Plano vazio = conta anterior, sem limite."""
    plan, until, promo = row
    if promo and until is not None and until > now:
        return ('completo',) + PLANS['completo']
    if plan in PLANS:
        return (plan,) + PLANS[plan]
    return ('anterior', 'Pioneiro', None)


def workspace_plan(auth_db, workspace, now):
    if not _columns_ready(auth_db):
        return ('anterior', 'Pioneiro', None)
    row = auth_db.execute('''SELECT u.plan,u.plan_until,u.promo_code FROM beta_memberships m
        JOIN beta_users u ON u.id=m.user_id WHERE m.workspace=? AND m.role='owner' ORDER BY u.id LIMIT 1''',
                          (workspace,)).fetchone()
    return effective(row, now) if row else ('anterior', 'Pioneiro', None)


def describe(db, user_id, now):
    if not _columns_ready(db):
        return None
    row = db.execute('SELECT plan,plan_until,promo_code FROM beta_users WHERE id=?', (user_id,)).fetchone()
    if not row:
        return None
    key, name, limit = effective(row, now)
    return dict(key=key, name=name, monthly_limit=limit,
                until=row[1] if key == 'completo' else None)


def movement_mark(db):
    try:
        return db.execute('SELECT COALESCE(MAX(id),0) FROM movements').fetchone()[0]
    except Exception:
        return None


def _month_count(db, month):
    return db.execute('''SELECT count(DISTINCT CASE WHEN transfer_id IS NULL THEN 'm'||id ELSE 't'||transfer_id END)
        FROM movements WHERE deleted=0 AND substr(day,1,7)=?''', (month,)).fetchone()[0]


def enforce(db, mark, plan):
    """Recusa a gravação inteira se ela criou lançamentos num mês acima do limite do plano."""
    key, name, limit = plan
    if limit is None or mark is None:
        return
    months = [row[0] for row in db.execute(
        'SELECT DISTINCT substr(day,1,7) FROM movements WHERE id>? AND deleted=0 ORDER BY 1', (mark,))]
    for month in months:
        if month and _month_count(db, month) > limit:
            shown = f'{month[5:7]}/{month[:4]}' if re.fullmatch(r'\d{4}-\d{2}', month) else month
            raise PlanLimitReached(
                f'O plano {name} permite até {limit} lançamentos por mês, e {shown} já chegou a esse limite. '
                'Nada foi gravado. Conheça os outros planos em /planos.')
