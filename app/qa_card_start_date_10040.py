from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from base64 import b64decode, b64encode
from datetime import date, timedelta
import csv
from io import BytesIO
import json
import os
from pathlib import Path
from secrets import token_bytes
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import serve_beta_guests as service
from beta_identity import AccessDenied, BetaIdentity
from beta_invites import BetaInvites
from beta_password_reset import BetaPasswordReset
from beta_registration import BetaRegistration, RegistrationUnavailable
from beta_writes import BoundAccounts
from contacts import Contacts
from cards import Cards
from key_envelopes import KeyEnvelopes
from payment_methods import PaymentMethods

with TemporaryDirectory() as folder:
    root = Path(folder).resolve()
    state = root / 'state'
    state.mkdir()
    (root / 'beta-convidados.keys').write_bytes(token_bytes(64))
    os.environ.update(STATE_DIRECTORY=str(state), CREDENTIALS_DIRECTORY=str(root))
    service.STATE_ROOT = state
    app = service.create_app()
    _, store, key, wrapping_key = service.startup()
    now = [time.time()]
    identity = BetaIdentity(store, state / 'identity.sqlite3', lambda: key, lambda: now[0])
    invites = BetaInvites(identity)
    notice = BetaRegistration.NOTICE_VERSION
    password = 'InicialQA2537!'
    credentials = {'email': 'convite-http@example.invalid', 'password': password}

    def request(path, expected, data=None, cookie='', query=''):
        body = json.dumps(data).encode() if data is not None else b''
        env = {'HTTP_HOST': 'terakron.com.br', 'HTTP_ORIGIN': 'https://terakron.com.br',
               'HTTP_COOKIE': cookie, 'wsgi.url_scheme': 'https', 'PATH_INFO': path,
               'REQUEST_METHOD': 'POST' if data is not None else 'GET', 'CONTENT_LENGTH': str(len(body)),
               'CONTENT_TYPE': 'application/json', 'QUERY_STRING': query, 'wsgi.input': BytesIO(body)}
        response = []
        payload = b''.join(app(env, lambda status, headers: response.append((int(status[:3]), dict(headers)))))
        assert response[0][0] == expected, (path, response[0][0], payload)
        return payload, response[0][1]

    assert b'id="invite"' in request('/entrar', 200)[0]  # 1.0088 r30: sem sessão, / serve a abertura
    assert 'Dinheiro organizado'.encode() in request('/', 200)[0]
    request('/api/beta/register', 400, dict(credentials, accepted_notice=notice))
    token = invites.issue(credentials['email'])
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    app.api.registration.register(**credentials,accepted_notice=notice,invite=token)
    request('/api/beta/register', 409, dict(credentials, accepted_notice=notice, invite=token))
    recovery = BetaPasswordReset(identity)
    recovery_code = recovery.issue(credentials['email'])
    grant = json.loads(request('/api/beta/recovery-code', 200,
        dict(email=credentials['email'], code=recovery_code))[0])['grant']
    request('/api/beta/recovery-code', 403, dict(email=credentials['email'], code=recovery_code))
    request('/api/beta/recovery-password', 400, dict(email=credentials['email'], grant=grant, password='12345'))
    request('/api/beta/recovery-password', 200, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/recovery-password', 403, dict(email=credentials['email'], grant=grant, password='RedefinidaQA734!'))
    request('/api/beta/login', 401, credentials)
    credentials['password'] = 'RedefinidaQA734!'
    payload, headers = request('/api/beta/login', 200, credentials)
    cookie = headers['Set-Cookie'].split(';')[0]
    workspace = json.loads(payload)['workspace']
    own='/api/workspaces/'+workspace
    bank=json.loads(request(own+'/accounts',201,dict(request_key='start-bank-10036',name='Banco QA',amount='100',initial_day='2026-01-01',account_type='unclassified'),cookie)[0])['id']
    data=dict(request_key='start-card-10036',name='Cartão QA',limit='1000',opening_due='',initial_balance='0',initial_day='2026-01-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    quote=json.loads(request(own+'/card-preview',200,data,cookie)[0]);cid=json.loads(request(own+'/cards',201,dict(data,expected_signature=quote['signature']),cookie)[0])['card_id']
    card=next(c for c in json.loads(request(own+'/cards',200,cookie=cookie)[0]) if c['id']==cid);aid=card['account_id'];assert card['initial_day']=='2026-01-01'
    token=cookie.split('=',1)[1]
    # Exercise both the deployed v15 schema and the previous v14 guard,
    # and restart again after migration to verify that v16 is accepted.
    from migration_guard import MigrationGuard
    import subprocess,sys
    finance=app.api.writes.finance
    startup=[sys.executable,'-B','-c',"import serve_beta_guests as service;from pathlib import Path;import os;service.STATE_ROOT=Path(os.environ['STATE_DIRECTORY']);service.create_app()"]
    for version in (14,15,16):
        with finance.bound(token,workspace,write=True) as (db,ctx):
            if version < 16:
                db.execute('DROP TABLE card_invoice_refunds')
            db.execute('DROP TABLE card_payment_plans')
            db.execute('DROP TRIGGER card_payment_source_prevent_restore')
            db.execute('DROP TRIGGER card_payment_source_restore')
            db.execute('DROP TABLE card_payment_source_debits')
            db.execute('UPDATE card_schema SET version=? WHERE id=1',(version,))
            before=MigrationGuard.capture(db,target_card_version=Cards.SCHEMA_VERSION)
        for _ in range(2):
            subprocess.run(startup,check=True,cwd=Path(__file__).resolve().parent)
            with finance.bound(token,workspace) as (db,ctx):
                MigrationGuard.verify(db,before)
                assert db.execute('SELECT version FROM card_schema WHERE id=1').fetchone()[0]==Cards.SCHEMA_VERSION
                assert db.execute("SELECT 1 FROM sqlite_master WHERE name='card_payment_plans'").fetchone()
                assert db.execute("SELECT 1 FROM sqlite_master WHERE name='card_payment_source_debits'").fetchone()
    payload=dict(filename='antes.csv',content='',source='start-date-test')
    # Explicit encoding avoids relying on source byte-literal locale.
    payload['content']=b64encode('data;tipo;descricao;valor;conta;estado;registro\n12/12/2025;despesa;Compra anterior;19.70;Cartão QA;confirmado;realizado\n'.encode()).decode()
    preview=json.loads(request(own+'/imports/preview',200,payload,cookie)[0])
    assert len(preview['rows'])==1 and preview['rows'][0]['errors']==[],preview['rows']
    edit=dict(request_key='start-date-edit-10036',card_id=cid,name='Cartão QA',payment_account_id=bank,limit='1000',initial_day='2025-11-01',closing_day=10,due_day=20,closing_policy='next')
    quote=json.loads(request(own+'/card-edit-preview',200,edit,cookie)[0]);assert quote['fields']['initial_day']=='2025-11-01'
    assert next(c for c in json.loads(request(own+'/cards',200,cookie=cookie)[0]) if c['id']==cid)['initial_day']=='2026-01-01'
    request(own+'/card-edit',200,dict(edit,expected_signature=quote['signature']),cookie)
    updated=json.loads(request(own+'/imports/preview',200,dict(payload,previous_preview=preview['preview_id']),cookie)[0]);assert not updated['rows'][0]['errors'],updated
    request(own+'/imports/commit',201,dict(preview_id=updated['preview_id'],lines=[2],allow_duplicates=False),cookie)
    late=dict(edit,request_key='late-start-date-10036',initial_day='2026-01-01');request(own+'/card-edit-preview',400,late,cookie)
    # Wrong signature, generic bank edit, and direct writes cannot bypass the card gate.
    request(own+'/card-edit',400,dict(edit,request_key='bad-start-signature',initial_day='2025-10-01',expected_signature='0'*64),cookie)
    from sqlcipher3 import dbapi2
    try:
        with finance.bound(token,workspace,write=True) as (db,ctx):
            BoundAccounts(db,ctx.user_id,'qa-no-card-date-grant',writable=True)
            db.execute('UPDATE accounts SET initial_day=? WHERE id=?',('2025-10-01',aid))
    except dbapi2.IntegrityError:pass
    else:raise AssertionError('Alteração direta de data foi aceita')
    try:
        with finance.bound(token,workspace,write=True) as (db,ctx):
            accounts=BoundAccounts(db,ctx.user_id,'qa-protected-opening',writable=True);accounts._context.card_edit_id=cid
            db.execute('UPDATE accounts SET cents=100 WHERE id=?',(aid,))
    except dbapi2.IntegrityError:pass
    else:raise AssertionError('Alteração do saldo foi aceita')
    with finance.bound(token,workspace) as (db,ctx):
        assert db.execute('SELECT initial_day,cents FROM accounts WHERE id=?',(aid,)).fetchone()==('2025-11-01',0)
        assert db.execute('SELECT cents FROM accounts WHERE id=?',(bank,)).fetchone()[0]==10000
    bank_csv = b64encode(b'data;tipo;descricao;valor;conta;estado;registro\n12/12/2025;despesa;Compra anterior;19.70;Banco QA;confirmado;realizado\n').decode()
    bank_preview = json.loads(request(own+'/imports/preview',200,
        dict(payload,content=bank_csv,source='qa-bank-date'),cookie)[0])
    assert bank_preview['rows'][0]['errors']
    with finance.bound(token,workspace,write=True) as (db,ctx):
        bank_account = BoundAccounts(db,ctx.user_id,'qa-ledger',writable=True)
        movement = bank_account.add_movement(dict(account_id=bank,kind='expense',
            day='2026-02-10',amount='20.00',description='Compra QA'))
    reference = f'm:{movement}'
    quote = json.loads(request(own+'/ledger-reversal-preview',200,
        dict(request_key='qa-ledger-preview',reference=reference),cookie)[0])
    payload = dict(request_key='qa-ledger-save',reference=reference,amount='10.00',day='2026-02-11',
                   description='Estorno QA',reason='Devolução',signature=quote['signature'])
    refund = json.loads(request(own+'/ledger-reversal',201,payload,cookie)[0])
    assert refund == json.loads(request(own+'/ledger-reversal',201,payload,cookie)[0])
    cancel_preview = dict(request_key='qa-ledger-cancel-preview', reversal_id=refund['id'])
    request(own+'/ledger-reversal-cancel-preview',401,cancel_preview)
    request(own+'/ledger-reversal-cancel-preview',400,dict(cancel_preview,reversal_id=False),cookie)
    preview = json.loads(request(own+'/ledger-reversal-cancel-preview',200,cancel_preview,cookie)[0])
    assert preview == {'original': {'description':'Compra QA','day':'2026-02-10','cents':2000}, 'canceled':False}
    with finance.bound(token,workspace) as (db,ctx):
        assert db.execute('SELECT deleted FROM movements WHERE id=?',(refund['movement_id'],)).fetchone()==(0,)
    request(own+'/ledger-reversal-cancel',200,dict(request_key='qa-ledger-cancel',
        reversal_id=refund['id'],reason='Revisão QA'),cookie)
    canceled = json.loads(request(own+'/ledger-reversal-cancel-preview',200,cancel_preview,cookie)[0])
    assert canceled == dict(preview,canceled=True)
    history = json.loads(request(own+'/ledger-reversal-preview',200,
        dict(request_key='qa-ledger-history',reference=reference),cookie)[0])['reversals']
    assert len(history) == 1 and history[0]['canceled'] and history[0]['cancellation']['reason'] == 'Revisão QA'
    print('APROVADO: prévia de cancelamento identifica a origem, não grava e preserva o motivo no original.')
    with finance.bound(token,workspace) as (db,ctx):
        assert db.execute('SELECT deleted FROM movements WHERE id=?',(movement,)).fetchone()==(0,)
        assert db.execute('SELECT deleted FROM movements WHERE id=?',(refund['movement_id'],)).fetchone()==(1,)
    report = json.loads(request(own+f'/card-invoices/{cid}',200,cookie=cookie)[0])
    due = next(row['due'] for row in report['invoices'] if row['remaining_cents']==1970)
    close = dict(request_key='qa-closing-prepare',card_id=cid,invoice_due=due,state='closed',reason='QA',
                 payment_mode='planned',payment=dict(source_id=bank,amount='10.00',day=(date.today()+timedelta(days=3)).isoformat()))
    quote = json.loads(request(own+'/card-invoice-close-preview',200,close,cookie)[0])
    request(own+'/card-invoice-close',201,dict(close,request_key='qa-closing-save',expected_signature=quote['signature']),cookie)
    report = json.loads(request(own+f'/card-invoices/{cid}',200,cookie=cookie)[0])
    identity = next(row['payment_plan']['id'] for row in report['invoices'] if row['due']==due)
    paid = dict(request_key='qa-payment-preview',card_id=cid,invoice_due=due,plan_id=identity,
                source_id=bank,day=date.today().isoformat(),amount='10.00')
    quote = json.loads(request(own+'/card-payment-preview',200,paid,cookie)[0])
    request(own+'/card-payments',201,dict(paid,request_key='qa-payment-realized',expected_signature=quote['signature']),cookie)
    print('APROVADO: migração 14/15/16 → 17 sem alterar dados, com regressão de início do cartão e importação. WSGI/SQLCipher fictício.')
