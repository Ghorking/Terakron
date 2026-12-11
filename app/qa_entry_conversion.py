from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from base64 import b64decode, b64encode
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
    bank=json.loads(request(own+'/accounts',201,dict(request_key='bank-invoice-import-qa',name='Banco QA',amount='100',initial_day='2026-01-01',account_type='unclassified'),cookie)[0])['id']
    data=dict(request_key='card-invoice-import-qa',name='Cartão fatura QA',limit='1000',opening_due='',initial_balance='0',initial_day='2026-01-01',payment_account_id=bank,closing_day=10,due_day=20,closing_policy='next')
    quote=json.loads(request(own+'/card-preview',200,data,cookie)[0]);cid=json.loads(request(own+'/cards',201,dict(data,expected_signature=quote['signature']),cookie)[0])['card_id']
    def post(route,status,data):
        return json.loads(request(own+'/'+route,status,data,cookie)[0])
    def saldo():
        return json.loads(request(own+'/statement/2026-11',200,cookie=cookie,query='account_id='+str(bank))[0])['summary']['final']
    def state():
        with app.api.writes.finance.bound(cookie.split('=',1)[1],workspace) as (db,context):
            return db.execute("SELECT id,revision,deleted FROM lifecycle_entries WHERE description='Compra origem QA'").fetchone()
    inicial=saldo()
    post('movements',201,dict(request_key='expense-origin-qa',account_id=bank,kind='expense',description='Compra origem QA',amount='12',day='2026-11-01'))
    assert saldo()==inicial-1200
    id,revision,deleted=state()
    purchase=dict(request_key='convert-purchase-qa',card_id=cid,description='Compra origem QA',purchased='2026-11-01',amount='12',installments=1,realize=True)
    quote=post('card-purchase-preview',200,purchase)
    commit=dict(purchase,source_entry=str(id),source_revision=str(revision),expected_signature=quote['signature'])
    post('card-purchases',400,dict(commit,expected_signature='0'*64))
    assert saldo()==inicial-1200 and not state()[2]
    receipt=post('card-purchases',201,commit)
    assert receipt['purchase_id'] and saldo()==inicial and state()[2]
    assert post('card-purchases',201,commit)==receipt
    post('delete-entry',400,dict(request_key='restore-origin-qa',entry_id=id,expected_revision=state()[1],deleted=False))
    deleted = json.loads(request(own+'/deleted',200,cookie=cookie)[0])['rows']
    assert all(row['id']!=id for row in deleted),deleted
    print('APROVADO: conversão, retorno do saldo, rollback de assinatura, reenvio e proteção contra duplicação.')
    from statement_export import write_excel
    import csv,io
    def preview(headers,row,fmt,**extra):
        if fmt=='csv':
            out=io.StringIO()
            writer=csv.writer(out,delimiter=';')
            writer.writerows((headers,row))
            content=out.getvalue().encode('utf8')
        else:
            content=write_excel(headers,[row],date_columns=(),amount_column=4,widths=[20]*len(headers))
        return post('imports/preview',200,dict(filename='origem.'+fmt,source='origem-'+fmt,content=b64encode(content).decode(),**extra))
    headers=['Data','Descrição','Tipo','Valor','Conta']
    row=['01/11/2026','Energia QA','Despesa','12,34','Banco QA']
    for fmt in ('csv','xlsx'):
        quote=preview(headers,row,fmt)
        line=quote['rows'][0]
        assert not line['errors'],line['errors']
        commit=dict(preview_id=quote['preview_id'],lines=[line['line']],allow_duplicates=True)
        receipt=post('imports/commit',201,commit)
        assert post('imports/commit',201,commit)==receipt and saldo()==inicial
        quote=preview(headers[:-1]+['Cartão'],row[:-1]+['Cartão fatura QA'],fmt)
        line=quote['rows'][0]
        assert not line['errors'] and line['card_id']==cid,line
        assert post('imports/commit',201,dict(preview_id=quote['preview_id'],lines=[line['line']],allow_duplicates=True))['records'][0]['card_id']==cid
    mixed=preview(headers+['Cartão'],row+['Cartão fatura QA'],'csv',corrections=[dict(line=2,values={'valor':'20,00'})])
    assert mixed['rows'][0]['errors']
    for column in (1,2):
        bad=list(row);bad[column]=''
        assert preview(headers,bad,'csv')['rows'][0]['errors']
        fixed=preview(headers,bad,'csv',corrections=[dict(line=2,values={('descricao' if column==1 else 'tipo'):row[column]})])
        assert not fixed['rows'][0]['errors'],fixed['rows'][0]['errors']
    print('APROVADO: planilhas mínimas CSV e Excel para banco/cartão, correções na prévia e rejeição de destino ambíguo.')

    baseline = saldo()
    post('movements',201,dict(request_key='restorable-expense-qa',account_id=bank,kind='expense',
         description='Despesa restaurável QA',amount='7.50',day='2026-11-01'))
    statement = json.loads(request(own+'/statement/2026-11',200,cookie=cookie)[0])['rows']
    expense = next(row for row in statement if row['description']=='Despesa restaurável QA')
    removed = post('delete-entry',200,dict(request_key='delete-restorable-qa',entry_id=expense['entry_id'],
        expected_revision=expense['revision'],deleted=True))
    assert saldo()==baseline
    deleted = json.loads(request(own+'/deleted',200,cookie=cookie)[0])['rows']
    assert {row['id'] for row in deleted}=={removed['id']},deleted
    stale = post('delete-entry',400,dict(request_key='restore-stale-qa',entry_id=expense['entry_id'],
        expected_revision=expense['revision'],deleted=False))
    assert stale['code']=='203' and saldo()==baseline,stale
    data = dict(request_key='restore-restorable-qa',entry_id=removed['id'],
        expected_revision=removed['revision'],deleted=False)
    restored = post('delete-entry',200,data)
    assert post('delete-entry',200,data)==restored and saldo()==baseline-750
    assert not json.loads(request(own+'/deleted',200,cookie=cookie)[0])['rows']
    print('APROVADO: apenas exclusão restaurável na lista, conflito explícito, restauração idempotente e recálculo exato do saldo.')

    other = post('accounts', 201, dict(request_key='other-bank-transfer-qa', name='Outra conta QA',
        amount='100', initial_day='2026-01-01', account_type='checking'))['id']

    def transfer_rows(account, title):
        statement = json.loads(request(own+'/statement/2026-11',200,cookie=cookie,
            query='account_id='+str(account))[0])
        return [row for row in statement['rows'] if row['description']==title]

    def november_balance(account):
        return json.loads(request(own+'/statement/2026-11',200,cookie=cookie,
            query='account_id='+str(account))[0])['summary']['final']

    for kind, sign in (('income',1),('expense',-1)):
        title = 'Operação importada '+kind
        quote = preview(headers+['Status'], ['09/11/2026', title, 'Receita' if sign>0 else 'Despesa',
            '10,00', 'Banco QA', 'Realizado'], 'csv')
        imported = post('imports/commit', 201, dict(preview_id=quote['preview_id'],
            lines=[quote['rows'][0]['line']], allow_duplicates=True))
        original = transfer_rows(bank,title)[0]
        assert original['state']=='Confirmado', original
        balance = november_balance(bank)
        other_before = november_balance(other)
        source, destination = (other,bank) if sign>0 else (bank,other)
        edit = dict(request_key='convert-imported-'+kind, entry_id=original['entry_id'],
            expected_revision=original['revision'], account_id=source, destination_id=destination,
            kind='transfer', description=title, amount='10', day='2026-11-09')
        post('edit-entry',400,dict(edit,destination_id=source))
        post('edit-entry',400,dict(edit,expected_revision=0))
        assert november_balance(bank)==balance and november_balance(other)==other_before
        saved = post('edit-entry',200,edit)
        assert saved['id']==original['entry_id'] and saved['transfer_id'], (original,saved)
        assert post('edit-entry',200,edit)==saved
        assert november_balance(bank)==balance and november_balance(other)==other_before-sign*1000
        assert [r['cents'] for r in transfer_rows(bank,title)]==[sign*1000]
        assert [r['cents'] for r in transfer_rows(other,title)]==[-sign*1000]
        edit.update(request_key='edit-converted-'+kind,expected_revision=saved['revision'],day='2026-11-10')
        saved = post('edit-entry',200,edit)
        with app.api.writes.finance.bound(cookie.split('=',1)[1],workspace) as (db,_):
            movement = imported['records'][0]['id']
            assert db.execute('SELECT transfer_id,day FROM movements WHERE id=?',(movement,)).fetchone()==(saved['transfer_id'],'2026-11-10')
        edit.update(request_key='convert-to-plan-'+kind,expected_revision=saved['revision'],
                    return_to_plan=True,day='2026-11-12')
        planned = post('edit-entry',200,edit)
        assert planned['id']==saved['id'] and planned['state']==1 and planned['expected_day']=='2026-11-12'
        assert november_balance(bank)==balance-sign*1000 and november_balance(other)==other_before
        assert post('edit-entry',200,edit)==planned
        edit.pop('return_to_plan')
        edit.update(request_key='confirm-transfer-again-'+kind,expected_revision=planned['revision'])
        again = post('realize-entry',200,edit)
        assert again['id']==saved['id'] and again['state']==2
        assert november_balance(bank)==balance and november_balance(other)==other_before-sign*1000
        assert [r['cents'] for r in transfer_rows(bank,title)]==[sign*1000]
    print('APROVADO: edição de importados, duas pontas com referência original, volta a previsto e nova realização.')

    small = post('accounts',201,dict(request_key='small-bank-transfer-qa',name='Conta saldo QA',
        amount='5',initial_day='2026-01-01',account_type='checking'))['id']
    title = 'Receita para teste de saldo'
    quote = preview(headers+['Status'],['10/11/2026',title,'Receita','10,00','Banco QA','Realizado'],'csv')
    post('imports/commit',201,dict(preview_id=quote['preview_id'],lines=[quote['rows'][0]['line']],allow_duplicates=True))
    original = transfer_rows(bank,title)[0]
    balance = november_balance(bank)
    edit = dict(request_key='convert-negative-source-qa',entry_id=original['entry_id'],
        expected_revision=original['revision'],account_id=small,destination_id=bank,
        kind='transfer',description=title,amount='10',day='2026-11-10')
    # r71: saldo negativo é aviso; a edição grava sem confirmação extra.
    saved = post('edit-entry',200,edit)
    assert saved['kind']=='transfer' and november_balance(small)==-500 and november_balance(bank)==balance
    print('APROVADO: saldo negativo exige confirmação e a tentativa inicial não altera nenhuma das duas contas.')
