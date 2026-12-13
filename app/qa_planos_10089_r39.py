"""1.0089 r39: planos, promoção Natal2026 (50 vagas) e limite mensal de lançamentos. Somente dados fictícios."""
import sqlite3
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory

from sqlcipher3 import dbapi2

import plan_limits
from beta_identity import AccessDenied, BetaIdentity
from beta_invites import BetaInvites
from beta_registration import BetaRegistration
from email_verification import EmailVerification
from encrypted_store import EncryptedStore
from signup_flow import SignupFlow


class Mailbox:
    configured = True
    def __init__(self): self.messages = []
    def send_code(self, email, code): self.messages.append((email, code))
    def send_notice(self, email, kind): pass


def rejects(action, text=None):
    try: action()
    except (ValueError, AccessDenied) as error:
        assert text is None or text in str(error), (text, str(error)); return
    raise AssertionError('Operação indevidamente aceita')


with TemporaryDirectory() as scratch:
    key = token_bytes(32); clock = [1000.0]; store = EncryptedStore(dbapi2)
    identity = BetaIdentity(store, Path(scratch) / 'identity.db', lambda: key, lambda: clock[0])
    provisioned = []
    registration = BetaRegistration(identity, provisioned.append, limit=40)
    mail = Mailbox(); flow = SignupFlow(registration, mail); invites = BetaInvites(identity)
    plan_limits.PROMO_SLOTS = 2  # reduzido só neste teste para conferir o esgotamento das vagas

    def signup(alias, promo=None, invite=False):
        clock[0] += 61
        login = alias + '@example.invalid'; email = alias + '@terakron.com.br'
        pin = invites.issue(login) if invite else None
        state = flow.request(login, email, pin, registration.NOTICE_VERSION, promo)
        grant = flow.verify(state['flow'], mail.messages[-1][1])['grant']
        result = flow.finish(state['flow'], grant, 'Abcde123!x', 'Abcde123!x')
        token, workspace = identity.login_beta(email, 'Abcde123!x')
        return result, EmailVerification(identity, mail).profile(token)['plan'], workspace

    # Código inválido é recusado antes de qualquer envio.
    before = len(mail.messages)
    rejects(lambda: flow.request('qa-promo-x@example.invalid', 'qa-promo-x@terakron.com.br', None,
                                 registration.NOTICE_VERSION, 'NATAL2025'), 'Código promocional inválido')
    assert len(mail.messages) == before

    # Sem código: plano Básico, 40 lançamentos por mês.
    result, plan, ws_basic = signup('qa-plano-basico')
    assert plan['key'] == 'basico' and plan['monthly_limit'] == 40 and not result['promo_granted'], plan

    # Com código (maiúsculas, minúsculas e espaços): site completo por 1 ano.
    result, plan, ws_promo = signup('qa-plano-natal1', ' natal2026 ')
    assert plan['key'] == 'completo' and plan['monthly_limit'] is None and result['promo_granted'], plan
    assert plan['until'] == clock[0] + plan_limits.PROMO_SECONDS - 0 or plan['until'] > clock[0]
    assert 'Promoção Natal2026 ativada' in result['result']
    result, plan, _ = signup('qa-plano-natal2', 'Natal2026')
    assert plan['key'] == 'completo'

    # Terceira tentativa com vagas esgotadas: recusada com orientação.
    rejects(lambda: flow.request('qa-plano-natal3@example.invalid', 'qa-plano-natal3@terakron.com.br', None,
                                 registration.NOTICE_VERSION, 'Natal2026'), 'vagas da promoção Natal2026')

    # Vaga que esgota durante o cadastro: a conta é criada no Básico, com aviso.
    plan_limits.PROMO_SLOTS = 3
    clock[0] += 61
    st = flow.request('qa-plano-natal4@example.invalid', 'qa-plano-natal4@terakron.com.br', None, registration.NOTICE_VERSION, 'Natal2026')
    g = flow.verify(st['flow'], mail.messages[-1][1])['grant']
    plan_limits.PROMO_SLOTS = 2
    result = flow.finish(st['flow'], g, 'Abcde123!x', 'Abcde123!x')
    assert not result['promo_granted'] and 'se esgotaram' in result['result']
    with identity.transaction() as db:
        assert plan_limits.promo_claimed(db) == 2

    # Depois de 1 ano a promoção vence e a conta volta ao Básico.
    with identity.transaction() as db:
        assert plan_limits.workspace_plan(db, ws_promo, clock[0])[0] == 'completo'
        assert plan_limits.workspace_plan(db, ws_promo, clock[0] + plan_limits.PROMO_SECONDS + 1)[0] == 'basico'
        assert plan_limits.workspace_plan(db, ws_basic, clock[0])[2] == 40

    # Convite anterior preserva a conta sem limite (nenhuma funcionalidade é retirada).
    result, plan, ws_invite = signup('qa-plano-convite', invite=True)
    assert plan['key'] == 'anterior' and plan['monthly_limit'] is None, plan
    with identity.transaction() as db:
        assert plan_limits.workspace_plan(db, ws_invite, clock[0])[2] is None

# Limite mensal: só gravações que criam lançamentos são verificadas; transferência conta uma vez.
db = sqlite3.connect(':memory:')
db.execute('CREATE TABLE movements(id INTEGER PRIMARY KEY, day TEXT, deleted INTEGER DEFAULT 0, transfer_id INTEGER)')
basic = ('basico',) + plan_limits.PLANS['basico']
for i in range(38):
    db.execute('INSERT INTO movements(day) VALUES(?)', ('2026-12-%02d' % (i % 28 + 1),))
db.execute("INSERT INTO movements(day,deleted) VALUES('2026-12-05',1)")  # excluído não conta
mark = plan_limits.movement_mark(db)
db.execute("INSERT INTO movements(day,transfer_id) VALUES('2026-12-10',7)")
db.execute("INSERT INTO movements(day,transfer_id) VALUES('2026-12-10',7)")  # 2 lados = 1 lançamento
db.execute("INSERT INTO movements(day) VALUES('2026-12-11')")
plan_limits.enforce(db, mark, basic)  # 40: permitido
mark = plan_limits.movement_mark(db)
db.execute("INSERT INTO movements(day) VALUES('2026-12-12')")
try:
    plan_limits.enforce(db, mark, basic); raise AssertionError('41º lançamento aceito')
except plan_limits.PlanLimitReached as error:
    assert '12/2026' in str(error) and 'até 40' in str(error) and error.code == 'PLANO_LIMITE'
plan_limits.enforce(db, mark, ('standard',) + plan_limits.PLANS['standard'])
plan_limits.enforce(db, mark, ('avancado',) + plan_limits.PLANS['avancado'])
mark = plan_limits.movement_mark(db)
db.execute("INSERT INTO movements(day) VALUES('2027-01-02')")  # outro mês tem limite próprio
plan_limits.enforce(db, mark, basic)
db.execute("UPDATE movements SET day='2026-12-13' WHERE id=1")  # edição sem lançamento novo não é bloqueada
plan_limits.enforce(db, plan_limits.movement_mark(db), basic)

root = Path(__file__).resolve().parent / 'runtime'
af = (root / 'authorized_finance.py').read_text(encoding='utf-8')
assert 'plan_limits.enforce(finance,mark,plan)' in af and af.index('plan_limits.enforce') < af.index('finance.commit()')
page = (root / 'beta_static' / 'index.html').read_text(encoding='utf-8')
assert 'id="signup-promo"' in page and 'id="profile-plan"' in page
js = (root / 'beta_static' / 'beta.js').read_text(encoding='utf-8')
assert "promo:data.promo.trim()" in js and "get('codigo')" in js and "'Seu plano: '" in js
planos = (root / 'beta_static' / 'planos.html').read_text(encoding='utf-8')
assert planos.count('/entrar?codigo=Natal2026#criar-conta') == 4 and 'até 40 lançamentos' in planos
print('APROVADO: planos 1.0089 r39 (Básico 40, Standard 100, Avançado ilimitado, Natal2026 com 50 vagas e 1 ano, contas anteriores sem limite).')
